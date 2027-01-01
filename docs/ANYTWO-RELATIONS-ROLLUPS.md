# Anytwo relations and rollups: API verification

Verification of the local client on 31 October 2026, read-only. No migration test was written into Anytwo.

## Relation

Source: [Anytwo data types](https://docs.any.org/database/data-types.html).

## Rollup

The local contract `GET /v1/openapi.json` does not advertise a dedicated “rollup” route. It does expose the generic property routes for collections/types and an `xFormat` that preserves its client namespace settings.

Reading properties already created in Test space confirms:

- `kind: object`, `xFormat.type: rollup`;
- JSON configuration serialized in `xFormat.anyui.rollup`;
- `relation.direction: own`, `relation.ownerId` and `relation.propertyId`;
- `target.ownerId` and `target.propertyId`;
- observed operators `calculate: sum` and `calculate: original`, with `showAs: number`.

Real examples are not copied into this document: personal identifiers and property names remain outside the repository.

## Fix and check of 1 November 2026

A relation restriction must set relation.targetTypes with the xKey of the target supertag. Without this restriction, the client also cannot offer the relation in the rollup editor. The target title uses the any.name identifier, associated with the target collection owner; the initially generated any / name pair matched no client choice.

After fixing the model imported into Sri, the client's real functions recognize the Projet → Name and Projet → Budget choices. The calculations return the expected names and the sums 100, 180 and 0. This validates these sum/original-value configurations; other operations still have to be verified. Property values were not rewritten.
