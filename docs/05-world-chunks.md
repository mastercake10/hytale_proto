# World and Chunk Data

## Chunk grid

Columns are grouped in 32×32 chunks; block sections are 32×32×32.

```text
cx = floor(x / 32)              local_x = floor(x) - cx * 32
cz = floor(z / 32)              local_z = floor(z) - cz * 32
index = ((y & 31) << 10) | ((z & 31) << 5) | (x & 31)   // local index in a section
```

[[SetColumn]] and [[SetChunk]] for the same chunk arrive in no fixed order.

## Chunk grids

Every chunk, block, fluid, heightmap, damage and unload packet starts its
fixed block with `i32 chunkGridNetworkId`. Grid `0` is the world itself; only
it is mirrored by the bot. Other ids are bounded grids: small block volumes
(1–4 sections per axis) attached to an entity, e.g. a moving structure. Their
packets use the same layouts, but coordinates are grid-local, so they must
never be written into the world. Grid ids are numbered from `1` per world.

### AddBoundedChunkGrid (124)

Starts tracking a bounded grid; its sections follow as normal chunk packets
with this grid id. Fixed size 23 bytes, uncompressed.

```packet
bound: client
summary: A bounded chunk grid attached to an entity
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId`      | `i32`      | Never `0`
4  | `xSize`                   | `u8`       | Sections, 1–4
5  | `ySize`                   | `u8`       | Sections, 1–4
6  | `zSize`                   | `u8`       | Sections, 1–4
7  | `attachedEntityNetworkId` | `i32`      | Entity the grid moves with
11 | `localPivotPoint`         | `f32` × 3  | Pivot in grid-local coordinates
```

### RemoveChunkGrid (125)

Drops the grid and all of its sections (entity out of view, or the grid is
resent). Fixed size 4 bytes, uncompressed.

```packet
bound: client
summary: Drop a bounded chunk grid
columns: Offset | Field Name | Field Type | Notes
0 | `chunkGridNetworkId` | `i32` | Never `0`
```

## SetColumn (138)

Top opaque block height per column. zstd-compressed. Fixed block 4108 bytes;
variable block starts right after it.

```packet
bound: client
summary: Compressed 32×32 height column
columns: Offset | Field Name | Field Type | Notes
0    | `chunkGridNetworkId` | `i32`  | See [Chunk grids](#chunk-grids)
4    | `x`       | `i32`            | Chunk coordinate
8    | `z`       | `i32`            | Chunk coordinate
12   | `height`  | `i32`[1024]      | Row-major by local z, then local x. `-2147483648` = void/unknown
4108 | `tintmap` | `VarInt` + bytes | Length-prefixed tint data
```

## SetChunk (131)

One block section. zstd-compressed.

```packet
bound: client
summary: Compressed chunk section data
columns: Offset | Field Name | Field Type | Notes
0  | Null bits      | `u8`         | bit0 `local_light`, bit1 `global_light`, bit2 `data`
1  | `chunkGridNetworkId` | `i32`  | See [Chunk grids](#chunk-grids)
5  | `x`            | `i32`        | Section coordinate
9  | `y`            | `i32`        | Section coordinate
13 | `z`            | `i32`        | Section coordinate
17 | `local_light`  | `i32` offset | Relative to byte 29, `-1` absent
21 | `global_light` | `i32` offset | Relative to byte 29, `-1` absent
25 | `data`         | `i32` offset | Relative to byte 29, `-1` absent
29 | Variable block | bytes        | Each field: `VarInt` length + bytes
```

The section's first block is at `(x * 32, y * 32, z * 32)`.

### Block section data

`data` holds three palettes in order: block, filler, rotation. All three use
the same format: a `u8` palette type, then entries, then the per-block array.

| Type | Name     | Entries   | Entry layout                                   | Block array |
|-----:|----------|-----------|------------------------------------------------|-------------|
| 0    | Empty    | none      | -                                              | none (all air / 0) |
| 1    | HalfByte | ≤ 16      | `u16 count`, then `u8 internal_id, i32 external_id, u16 block_count` | 16384 bytes, two nibbles per byte: high = even index, low = odd index |
| 2    | Byte     | ≤ 256     | as HalfByte                                    | 32768 × `u8` |
| 3    | Short    | ≤ 65536   | `u16 count`, then `u16 internal_id, i32 external_id, u16 block_count` | 32768 × `u16` LE |

The array holds internal ids indexed by the local index; the palette maps them
to external ids (block type id, filler, rotation).

**Filler** (also in `ServerSetBlock`/`SetBlockCmd`): multi-cell blocks (double
chests, doors, beds, …) occupy several cells; the block's base cell has filler
`0`, every other cell stores its offset from the base, packed
`(dx & 31) | (dz & 31) << 5 | (dy & 31) << 10`, each 5-bit signed.
Base = cell − offset. The server resolves an interaction on a filler cell to
the base cell, so both halves of a double chest open the same container.

## ServerSetBlock (140)

One block update. Fixed size 23 bytes, uncompressed.

```packet
bound: client
summary: One block update
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
4  | `x`        | `i32`
8  | `y`        | `i32`
12 | `z`        | `i32`
16 | `block_id` | `i32` | `0` = air/empty
20 | `filler`   | `i16`
22 | `rotation` | `u8`  | See [Rotations](08-glossary.md#rotations)
```

## ServerSetBlocks (141)

Batched block updates in one section. Uncompressed.

```packet
bound: client
summary: Batched block updates
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
4  | `x`    | `i32`         | Section coordinate
8  | `y`    | `i32`         | Section coordinate
12 | `z`    | `i32`         | Section coordinate
16 | `cmds` | SetBlockCmd[] | `VarInt` count + commands
```

`SetBlockCmd`, 9 bytes. World position = `section * 32 + local`, local from
`index` via the [Chunk grid](#chunk-grid) formula.

| Offset | Field Name | Field Type |
|-------:|------------|------------|
|      0 | `index`    | `i16`      |
|      2 | `block_id` | `i32`      |
|      6 | `filler`   | `i16`      |
|      8 | `rotation` | `u8`       |

## UpdateBlockDamage (144)

Block damage display; not a block change. Fixed size 24 bytes, uncompressed.

```packet
bound: client
summary: Block damage/progress display
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
4  | `position` | `i32` × 3 | x, y, z
16 | `damage`   | `f32` |
20 | `delta`    | `f32` |
```

`UpdateBlockDamages` (117) batches one section: `i32 chunkGridNetworkId`,
section `x`, `y`, `z` (`i32` each), then `VarInt` count × 10-byte commands
(`index` `i16`, `damage` `f32`, `delta` `f32`).

## Unloads

All uncompressed except `UnloadChunks`.

| Packet | Id | Layout |
|--------|---:|--------|
| `UnloadChunk`   | 135 | `i32 chunkGridNetworkId`, chunk `x`, `z` (12 bytes) |
| `UnloadSection` | 137 | `i32 chunkGridNetworkId`, section `x`, `y`, `z` (16 bytes) |
| `UnloadChunks`  | 182 | zstd-compressed. Null bits `u8` (bit0 `sections`, bit1 `columns`), `i32 chunkGridNetworkId`, two `i32` offsets relative to byte 13; `sections` = `VarInt` n + n × `i32` as x, y, z triples, `columns` = x, z pairs |
| `ClearChunks`   | 139 | empty: drop everything |

The server batches its view-distance unloads into `UnloadChunks`.

## Fluids

Fluids (water, lava, tar, slime, poison, fire) are a separate per-section
layer, not block ids. A cell can hold a block id 0 and a fluid at the same
time. Like [[SetChunk]], the section packets arrive on the chunk stream.

### SetFluids (136)

zstd-compressed. One per section, also for sections with no fluid.

```packet
bound: client
summary: Fluid layer of one 32x32x32 section
columns: Offset | Field Name | Field Type | Notes
0  | Null bits | `u8`  | bit0 `data`
1  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
5  | `x`       | `i32` | section x
9  | `y`       | `i32` | section y
13 | `z`       | `i32` | section z
17 | `data`    | VarInt length + bytes | if bit0
```

`data` = palette type `u8` + palette body (same formats as the [[SetChunk]]
block palette; values are fluid ids, 0 = none) + `hasLevels` `u8` + 16384 level
bytes if set. Levels are nibbles: even cell index in the low 4 bits, odd index
in the high 4 bits.

### ServerSetFluid (142)

Fixed size 21 bytes, uncompressed.

```packet
bound: client
summary: Set the fluid of one cell
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
4  | `x`       | `i32` | world x
8  | `y`       | `i32` | world y
12 | `z`       | `i32` | world z
16 | `fluidId` | `i32` | 0 = none
20 | `level`   | `i8`  |
```

### ServerSetFluids (143)

Uncompressed.

```packet
bound: client
summary: Set the fluid of several cells in one section
columns: Offset | Field Name | Field Type | Notes
0  | `chunkGridNetworkId` | `i32` | See [Chunk grids](#chunk-grids)
4  | `x`    | `i32` | section x
8  | `y`    | `i32` | section y
12 | `z`    | `i32` | section z
16 | `cmds` | VarInt count + count × 7 bytes | `index` `i16` (section index), `fluidId` `i32`, `level` `i8`
```

### UpdateFluids (83)

Sent at join, zstd-compressed.

```packet
bound: client
summary: Fluid type table
columns: Offset | Field Name | Field Type | Notes
0 | Null bits    | `u8`  | bit0 `fluids`
1 | `updateType` | `u8`  |
2 | `fluids`     | VarInt count + entries | `i32` id + Fluid struct each
```

The Fluid struct has a 47-byte fixed block; the `Id` string offset slot is at +23 and
`Id` is the first variable field. Observed ids (one build): 2 `Water_Source`,
8 `Lava_Source`, 11 `Water`, 14 `Lava`, 15 `Water_Finite`, plus Tar, Slime,
Poison and Fire variants.

## Block type ids

Block ids in sections and block updates index the block-type list sent at join
in `UpdateBlockTypes` (zstd-compressed; header `u8 nullBits`, `u8 UpdateType`,
`u8` flags (bit0 updateBlockTextures, bit1 updateModelTextures, bit2
updateModels, bit3 updateMapGeometry), then at offset 3 a `VarInt` count and
`{i32 id, BlockType}` entries without length prefix). The other id-keyed asset
tables use the same header without the flags byte: the map starts at offset 2.
The header carries no id bound.

Ids are assigned when the server loads its assets, in no fixed order. They are
stable while the server runs and change between server starts. Always resolve
names from the current join's list.

`BlockType` name fields: 177-byte fixed block (first 4 bytes are null bits),
then 25 `i32` variable-field offsets, variable block at `+277`.

| Offset | Field  | Notes |
|-------:|--------|-------|
| `+177` | `item` | VarString; when present it is the first variable field (offset `0`) |
| `+181` | `name` | VarString |

State variants have their own id, a name like
`*<Item>_State_Definitions_<State>`, and share the base `item`.

Breaking: the item asset's `BlockType.Gathering.Breaking.GatherType`
(`Rocks`, `Woods`, `Soils`, ...) selects which `Tool.Specs[].Power` of a tool
applies.

## Block components

Server-side block components are stored with the chunk but are not part of
[[SetChunk]], which carries only block ids, rotation/filler data and light. A
component reaches clients only if it registers a chunk-load packet system
(`ChunkStore.LoadPacketDataQuerySystem`), which sends its own packet when the
chunk loads (e.g. `MusicEmitterBlock` → `SetBlockMusicEmitter`). Bed ownership
(`RespawnBlock.OwnerUUID`) does not: no packet tells a client who owns a bed;
using someone else's bed only returns `server.customUI.respawnPointClaimed`.
