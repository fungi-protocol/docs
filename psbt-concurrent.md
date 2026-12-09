# Concurrent PSBT Construction

## Abstract

This document extends BIP 370 with new PSBT fields and rules for constructing transactions concurrently, so participants no longer need to agree on the order in which inputs and outputs are added. Inputs and outputs are treated as unordered sets instead of ordered lists, and a strict *Combiner* restricts the BIP 174 *Combiner* by failing on conflicting values while extending it to non-identical PSBTs that may overlap. An ordering procedure then produces a consistent PSBT that can be handled by the normal BIP 174 roles.

## Motivation

In a distributed system, it is easier to deliver messages without guaranteeing that the order of delivery is consistent across nodes. To build a transaction, participants need to agree on which inputs it spends, which outputs it creates, and how those inputs and outputs are ordered. They don't need to agree on the order in which those inputs and outputs were added.

## Background

### BIP 174 Combiner

BIP 174 defines *Combiner* functionality. Its purpose is to integrate information added by either the *Updater* or *Signer* roles to divergent copies of a PSBT. According to the specification, the Combiner is intended for PSBTs whose underlying unsigned transactions are identical.

### BIP 370 Constructor

BIP 370 introduced a *Constructor* role, which allows signaling that the inputs or outputs of a PSBT are modifiable. Arbitrary mutation of the inputs and outputs is then allowed, but this assumes such state updates are done sequentially. The Combiner role is mostly unchanged in BIP 370: as in BIP 174, it only combines PSBTs for the same unsigned transaction, which BIP 370 expresses as having the same [unique identifier](https://github.com/bitcoin/bips/blob/master/bip-0370.mediawiki#user-content-Unique_Identification). This constrains it to PSBTs that spend the same inputs and create the same outputs in the same order. This facilitates aggregating signatures from multiple participants in any order, but has limited usefulness during the construction of the PSBT.

### `joinpsbts`

Bitcoin Core implements a [`joinpsbts`](https://bitcoincore.org/en/doc/32.0.0/rpc/rawtransactions/joinpsbts/) RPC command that allows merging PSBTs, so long as their input sets are disjoint.

`joinpsbts` is not idempotent with respect to inputs, as joining an identical PSBT will include the same inputs and will fail closed. It is also not idempotent with respect to outputs but unfortunately does not fail closed, potentially leading to overpaying.

`joinpsbts` shuffles inputs and outputs after merging, so it is neither associative nor commutative, and replicas (participants' copies of the PSBT) that join the same PSBTs in a different order end up with different copies.

A deterministic sort would make `joinpsbts` associative and commutative, but it doesn't fix output idempotence. Without a [unique identifier for each output](#unique-identifiers-for-outputs), `joinpsbts` can't tell a duplicate output apart from a second, identical one.

## Specification

The key words "MUST", "MUST NOT", "SHOULD", "SHOULD NOT", and "MAY" in this document are to be interpreted as described in RFC 2119.

The new field types for distributed PSBT construction are as follows:

### New global types

> [!NOTE]
> Field values are currently TBD, and as implemented, the name (e.g. `PSBT_GLOBAL_TX_UNORDERED`) is used as the proprietary field type.

| Name | `keytype` | `keydata` | `keydata` Description | `valuedata` | `valuedata` Description |
| --- | --- | --- | --- | --- | --- |
| Transaction Unordered Flag | `PSBT_GLOBAL_TX_UNORDERED = TBD` | None | No key data | `<8-bit uint>` | If present, MUST be `0x03` [^tx-unordered] to indicate inputs and outputs are unordered. |
| Session Identifier | `PSBT_GLOBAL_SESSION_ID = TBD` | None | No key data | `<bytes session identifier>` | 16 to 32 bytes of uniform randomness identifying a transaction construction session. Used to derive deterministic sort keys when explicit per-map sort keys are absent. MUST be present while `PSBT_GLOBAL_TX_UNORDERED` is set. |
| Sort Key Derivation Mode | `PSBT_GLOBAL_SORT_KEY_DERIVATION = TBD` | None | No key data | `<8-bit uint>` | A value of `0x01` indicates all sort keys MUST be deterministically derived. A value of `0x00` indicates only explicit sort keys are allowed. If absent, missing explicit sort keys are derived. |

### New per-input types

| Name | `keytype` | `keydata` | `keydata` Description | `valuedata` | `valuedata` Description |
| --- | --- | --- | --- | --- | --- |
| Input Sort Key | `PSBT_IN_SORT_KEY = TBD` | None | No key data | `<bytes sort key>` | 8 to 32 bytes, compared lexicographically to order inputs. |

### New per-output types

| Name | `keytype` | `keydata` | `keydata` Description | `valuedata` | `valuedata` Description |
| --- | --- | --- | --- | --- | --- |
| Output Unique Identifier | `PSBT_OUT_UNIQUE_ID = TBD` | None | No key data | `<bytes unique identifier>` | 16 to 32 bytes. Universally unique identifier for output map identity under unordered output semantics. |
| Output Sort Key | `PSBT_OUT_SORT_KEY = TBD` | None | No key data | `<bytes sort key>` | 8 to 32 bytes, compared lexicographically to order outputs. |

### Strict Combiner

BIP 174 lets a [Combiner](https://github.com/bitcoin/bips/blob/master/bip-0174.mediawiki#user-content-Combiner) resolve a key that has two different values by picking either one. That is safe when every PSBT shares the same unsigned transaction, because the worst outcome is an invalid signature. Once inputs and outputs can differ between copies, picking one value can change what the transaction spends or pays, and the result depends on the order in which copies were combined.

A strict Combiner therefore MUST fail when the same key has conflicting values.[^conflict-ok] With this rule, the transaction effects of combining a set of PSBTs do not depend on the order or grouping of the combinations, or on whether a PSBT is combined more than once.[^consensus-valid] The following sections define exceptions that keep these properties.

Moreover, a strict Combiner is no longer required to enforce that two PSBTs share a unique identifier. Instead, the strict Combiner must ensure that the two PSBTs share a `PSBT_GLOBAL_SESSION_ID` -- which is already enforced by the conflict rule above. Missing keys do not conflict however, so a strict Combiner MUST fail if either PSBT lacks `PSBT_GLOBAL_SESSION_ID`.[^missing-session-id]

#### Combining PSBTs

Reordering a transaction's inputs or outputs does not change which coins it spends or which payments it creates. Treating them as unordered sets is what lets us combine PSBTs that are not identical.

To represent this, we define a global field `PSBT_GLOBAL_TX_UNORDERED`, indicating whether the order of inputs and outputs should be ignored. When present, its value MUST be `0x03`, indicating the transaction is unordered.[^tx-unordered] In this document, the field is *set* when present and *cleared* when removed.

When `PSBT_GLOBAL_TX_UNORDERED` is set, the input and output maps are not distinguished by their index, but instead by a unique identifier defined for each [input](#unique-identifiers-for-inputs) or [output](#unique-identifiers-for-outputs).

Inputs or outputs with identical unique identifiers are merged by combining their key-value pairs with the stricter, idempotent combination [defined above](#strict-combiner). After merging the inputs and outputs that appear in both PSBTs, the strict Combiner additionally keeps the ones that appear in only one of them.
The strict Combiner MUST update `PSBT_GLOBAL_INPUT_COUNT` and `PSBT_GLOBAL_OUTPUT_COUNT` to reflect the counts of the combined input or output sets.

The strict Combiner MUST fail if the combined PSBTs differ in their input or output sets unless the corresponding `PSBT_GLOBAL_TX_MODIFIABLE` flag is set. If a set is unmodifiable, the strict Combiner can still combine differing fields associated with the same inputs and outputs.[^tx-modifiable] `PSBT_GLOBAL_TX_MODIFIABLE` MUST be present while `PSBT_GLOBAL_TX_UNORDERED` is set.[^tx-modifiable-two]

Unordered PSBTs MUST be [ordered](#ordering-inputs-and-outputs). [^shuffle]

#### Unique identifiers for inputs

Inputs are identified by their outpoint, i.e. the tuple of their `PSBT_IN_PREVIOUS_TXID` and `PSBT_IN_OUTPUT_INDEX`, both of which MUST be set according to BIP 370.

#### Unique identifiers for outputs

Outputs are identified by a new `PSBT_OUT_UNIQUE_ID` field, which MUST be 16 to 32 bytes of uniform randomness.[^variable-size]

This ensures that repeated addition of the same output is idempotent, and that if two replicas both attempt to add an identical output (same `PSBT_OUT_AMOUNT` and `PSBT_OUT_SCRIPT`), it will still result in two copies of the output as intended. This is important because a transaction with only a single copy will appear correct but end up losing the value of all missing copies to mining fees.

### Ordering inputs and outputs

Clearing the `PSBT_GLOBAL_TX_UNORDERED` field fixes the order of the inputs and outputs. Due to `joinpsbts`'s shuffling requirement and the unpredictability of a concurrent setting, the given order will in general not be consistent across replicas, resulting in diverging unsigned transactions.

For consistent ordering, we define explicit (`PSBT_IN_SORT_KEY` and `PSBT_OUT_SORT_KEY`) and derived sort keys for inputs and outputs. Inputs and outputs are sorted by comparing their sort keys lexicographically as byte strings, with a key that is a prefix of another sorting first. Sort keys MUST be unique among the inputs and among the outputs.

`PSBT_GLOBAL_TX_UNORDERED` SHOULD NOT be cleared until every input and output has a sort key, explicit or derived, and the inputs and outputs have been sorted.

At sorting time, every input and output MUST have a sort key defined. There are three possibilities:[^why-three] all keys must be explicitly provided, some keys may be derived, or all keys must be derived, as determined by the `PSBT_GLOBAL_SORT_KEY_DERIVATION` field. Key derivation is always infallible since `PSBT_GLOBAL_SESSION_ID` MUST be set.

| Explicit sort keys | `PSBT_GLOBAL_SORT_KEY_DERIVATION=0x00` | `PSBT_GLOBAL_SORT_KEY_DERIVATION` omitted | `PSBT_GLOBAL_SORT_KEY_DERIVATION=0x01` |
| --- | --- | --- | --- |
| none | INVALID | Derive every sort key. | Derive every sort key. |
| some but not all | INVALID | Derive missing sort keys. | INVALID |
| every input and output | Use the explicit keys. | No sort keys are derived. Use the explicit sort keys. | INVALID |

#### Explicit sort keys

If `PSBT_GLOBAL_SORT_KEY_DERIVATION` is set to `0x00`, every input and output MUST have an explicit sort key. Clients SHOULD choose explicit sort keys so that the resulting order does not reveal which software built the transaction or which inputs and outputs belong to the same participant.[^explicit-sort-keys]

#### Derived sort keys

If the global field `PSBT_GLOBAL_SORT_KEY_DERIVATION` is set to `0x01`, input and output sort keys MUST NOT be set and every sort key is derived (as [defined below](#derivation-rules)). [^derived-sort-keys]

##### Derivation rules

The input sort key MUST be computed as a BIP 340-style tagged hash, with the tag `ConcurrentPSBTDerivedSorting`, of the concatenation of:

1. the field commitment of `PSBT_GLOBAL_SESSION_ID`
2. the field commitment of `PSBT_IN_PREVIOUS_TXID` and `PSBT_IN_OUTPUT_INDEX`

The output sort key MUST be computed as a BIP 340-style tagged hash, with the tag `ConcurrentPSBTDerivedSorting`, of the concatenation of:

1. the field commitment of `PSBT_GLOBAL_SESSION_ID`
2. the field commitment of `PSBT_OUT_UNIQUE_ID`

```python
bip_name = "BIP-???? (concurrent PSBTs) version 1"
fields_tag = tagged_hash(bip_name, "PSBT field commitment")

session_id_tag = tagged_hash(fields_tag, "PSBT_GLOBAL_SESSION_ID")
output_id_tag = tagged_hash(fields_tag, "PSBT_OUT_UNIQUE_ID")
input_id_tag = tagged_hash(fields_tag, "PSBT_IN_PREVIOUS_TXID" + "PSBT_IN_OUTPUT_INDEX")

def output_sort_key(session_id, output_id):
    return tagged_hash(
        "ConcurrentPSBTDerivedSorting",
        tagged_hash(session_id_tag, session_id)
        + tagged_hash(output_id_tag, output_id)
    )

def input_sort_key(session_id, previous_txid: bytes, output_index: int):
    return tagged_hash(
        "ConcurrentPSBTDerivedSorting",
        tagged_hash(session_id_tag, session_id)
        + tagged_hash(input_id_tag, previous_txid + output_index.to_bytes(4, "little"))
    )

```

#### Mixed

If `PSBT_GLOBAL_SORT_KEY_DERIVATION` is omitted, explicit sort keys are used where present and every missing sort key is derived.[^mixed-mode]

### Unique Identifier

BIP 370 defines a [unique identifier](https://github.com/bitcoin/bips/blob/master/bip-0370.mediawiki#user-content-Unique_Identification) for a version 2 PSBT. This section extends it to unordered PSBTs. This identifier captures the current state of the PSBT, letting replicas check whether their copies agree. Two unordered PSBTs have the same unique identifier if and only if they spend the same inputs, create the same outputs with the same `PSBT_OUT_UNIQUE_ID` values, have the same transaction version and locktime, and have the same session identifier. Input and output order is ignored, as are sequence numbers, which BIP 370 also excludes.

Inputs and outputs [are sorted](#ordering-inputs-and-outputs) using the rules above.

The unique identifier MUST be computed as a BIP 340-style tagged hash, with the tag `ConcurrentPSBTUnordered`, of the concatenation of:

1. the BIP 370 unique identifier of the sorted transaction
2. the field commitment of `PSBT_GLOBAL_SESSION_ID`
3. for each output, in sorted order, the field commitment of its `PSBT_OUT_UNIQUE_ID`

```python
bip_name = "BIP-???? (concurrent PSBTs) version 1"
fields_tag = tagged_hash(bip_name, "PSBT field commitment")

session_id_tag = tagged_hash(fields_tag, "PSBT_GLOBAL_SESSION_ID")
output_id_tag = tagged_hash(fields_tag, "PSBT_OUT_UNIQUE_ID")

def unique_id(psbt):
    sorted_psbt = sort(psbt)
    return tagged_hash(
        "ConcurrentPSBTUnordered",
        sorted_psbt.bip370_unique_id()
        + tagged_hash(session_id_tag, psbt.session_id)
        + b"".join(tagged_hash(output_id_tag, out.unique_id) for out in sorted_psbt.outputs),
    )
```

The tag keeps the identifier of an unordered PSBT distinct from the identifier of an ordered PSBT with the same contents, even when it has no outputs.

### Divergence and SIGHASH flags

Signers MUST sign Taproot inputs with `SIGHASH_DEFAULT` and non-Taproot inputs with `SIGHASH_ALL`, and MUST fail if `PSBT_IN_SIGHASH_TYPE` specifies any other type.[^sighash-all] A strict Combiner MUST fail if the Has SIGHASH_SINGLE flag (bit 2) of `PSBT_GLOBAL_TX_MODIFIABLE` is set, or if any input carries a signature with any other sighash type.

If a signer uses `SIGHASH_ANYONECANPAY`, `SIGHASH_NONE` or `SIGHASH_SINGLE`, the signature stays valid for a family of transactions that do not have the same effects. At minimum, this makes the transaction ID malleable, so the transaction cannot be used with any protocol that needs pre-signed descendant transactions.

The transactions in that family can also differ enough in what they spend or pay that funds can be lost, not only through cheating but also because a contribution was left out. `SIGHASH_DEFAULT` and `SIGHASH_ALL` commit to every input and output, so a signature cannot authorize a transaction the signer did not intend.

## Backward Compatibility

This document does not define a new PSBT version. It extends BIP 370.

Existing software can parse and preserve the new fields as [BIP 174 requires](https://github.com/bitcoin/bips/blob/master/bip-0174.mediawiki#extensibility), but cannot interpret them. Clients that do not implement the new rules from this specification therefore cannot take part in unordered construction, and MUST NOT be used to combine PSBTs while `PSBT_GLOBAL_TX_UNORDERED` is set.

Clients convert to BIP 174 by carrying the new fields as proprietary fields, then following the BIP 370 conversion. Convert a BIP 174 PSBT to BIP 370 before sorting or applying the strict Combiner.

While `PSBT_GLOBAL_TX_UNORDERED` is set, PSBTs MUST be combined only by a strict Combiner, not the BIP 174 Combiner. Once `PSBT_GLOBAL_TX_UNORDERED` is cleared, the PSBT is semantically the same as a BIP 370 or BIP 174 PSBT. The new fields need not be retained.

For BIP 174, input unique identifiers may be extracted from the unsigned transaction in the global map. For BIP 370, they may be extracted from the input map (`PSBT_IN_PREVIOUS_TXID` and `PSBT_IN_OUTPUT_INDEX`). However, output unique identifiers MUST NOT be derived from the output maps (`PSBT_OUT_AMOUNT` and `PSBT_OUT_SCRIPT`). Instead, each output MUST be assigned a fresh, random `PSBT_OUT_UNIQUE_ID` as [defined above](#unique-identifiers-for-outputs).

## Examples

A collaborative transaction construction protocol between *N* participants. Each participant *i* adds its own inputs and outputs, then combines the PSBTs it receives from the others. Once every wallet's inputs and outputs are present, wallets clear `PSBT_GLOBAL_TX_MODIFIABLE`, sort the inputs and outputs, clear `PSBT_GLOBAL_TX_UNORDERED`, and sign.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420}}}%%
flowchart TD
    CC[Creator / Constructor] --> Pop

    subgraph Wi ["Wallet i"]
        direction TB
        Pop["PSBT populated with<br/>Wallet i's inputs and outputs"]
        Pop --> Join["Send and join received PSBTs<br/>from other wallets"]
        Join --> Final["Clear PSBT_GLOBAL_TX_MODIFIABLE.<br/>PSBT with final inputs and outputs"]
        Final --> Clear["Sort inputs and outputs,<br/>then clear PSBT_GLOBAL_TX_UNORDERED"]
        subgraph us ["Updater / Signer"]
            SIG["Wallet i's signed PSBT"]
        end
        Clear --> SIG
    end

    SIG --> OUT[Combiner]
```

## Reference Implementation

Rust implementation: <https://github.com/fungi-protocol/concurrent-psbt/>

## Test Vectors

// TODO: add link to test vectors

## Open Questions

- **Extend BIP 370 or define PSBT version 3?** A version 3 PSBT would ensure clients enforce the new rules unambiguously; however, we risk widening the scope more than we need to. If the new fields were added as only a BIP 370 extension, clients that do not implement this specification would fail combining with the BIP 174 Combiner as it only allows merging identical PSBTs. At worst, a signature made before sorting is invalidated.

## Rationale

Rationale is given in the footnotes below, referenced from the specification where each decision applies.

[^tx-unordered]: This specification does not mark inputs and outputs unordered independently. No known use case requires that. `0x03` sets both bits: bit 0 (`0x01`) for inputs and bit 1 (`0x02`) for outputs, mirroring `PSBT_GLOBAL_TX_MODIFIABLE`. A later specification can allow either bit independently and still overlap this one when both are set.

[^shuffle]: An unordered transaction may leak the sequence of actions that built the transaction. Depending on the application, this may be a privacy liability. An unordered transaction has the same transaction effects after a sort.

[^variable-size]: Identifiers are opaque but have variable size to allow for application-specific details. For example, stateless devices can include a message authentication code to authenticate their own contributions.

[^why-three]: Why three values instead of two? `0x00` and `0x01` each allow exactly one outcome: only explicit keys, or only derived keys. A PSBT that doesn't match fails at sort time instead of silently falling back to mixed mode. Mixed mode is opt-in by omission, and only then can the outcome depend on which keys happen to be present.

[^derived-sort-keys]: Derived sort keys need not be written into the PSBT. Derive them, sort, and discard them.

[^explicit-sort-keys]: Explicit sort keys may fingerprint the client that chose them. Derived sort keys are unpredictable because `PSBT_GLOBAL_SESSION_ID` must contain at least 128 bits of randomness. Explicit sort keys have no such requirement, and the order they produce is visible in the final transaction. A predictable scheme may be a privacy liability.

[^sighash-all]: No known use case needs other sighash flags in a multiparty transaction of three or more participants. Specify a carve-out in a separate document if one appears, for example Kickstarter-style crowdfunding with `SIGHASH_ANYONECANPAY|SIGHASH_ALL` signing.

[^tx-modifiable]: `PSBT_GLOBAL_TX_MODIFIABLE` does not restrict reordering of input or output maps, and MAY stay set after `PSBT_GLOBAL_TX_UNORDERED` is cleared.

[^tx-modifiable-two]: An omitted `PSBT_GLOBAL_TX_MODIFIABLE` flag implies both inputs and outputs are frozen, however, missing fields do not conflict. In the worst case, an unmodifiable PSBT may be modifiable again. To prevent this, we require `PSBT_GLOBAL_TX_MODIFIABLE` to be explicitly present during the lifetime of concurrent transaction construction.

[^mixed-mode]: Mixed mode allows participants to fix the relative order of some of their own inputs and outputs with explicit sort keys while the PSBT is merged with other participants' contributions, whose keys are derived.

[^conflict-ok]: Are there certain keys where it would be acceptable to have conflicting values? Yes (e.g., the leaf hashes of `PSBT_IN_TAP_BIP32_DERIVATION`, which could be merged as a set union); however, the PSBT format forbids duplicate keys. Custom join procedures would require BIP extensions and are outside the scope of this BIP.

[^consensus-valid]: The strict Combiner does not guarantee a consensus-valid transaction. For example, two `OP_CHECKLOCKTIMEVERIFY`-encumbered coins cannot be spent together if one has a height-based and the other a time-based locktime constraint. Restricting which inputs and outputs may be added so that every combination is valid is out of scope.

[^missing-session-id]: Older clients that predate this specification may not include the mandatory `PSBT_GLOBAL_SESSION_ID` field.
