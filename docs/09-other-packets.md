# Other Packets

Packets not covered on another page.

```packets
3 | Ping | client | Keepalive / latency probe
4 | Pong | server | Reply to Ping
5 | NetworkTick | client | Tick duration and server tick number
100 | SetClientId | client | Assigns the client's network entity id
105 | ClientReady | server | Client chunk/gameplay readiness flags
111 | MouseInteraction | server | Mouse button and targeted block/entity
2 | ServerDisconnect | client | Disconnect with type and optional reason
146 | UpdateTime | client | Current in-game time
```

Fixed layouts (no variable block unless noted):

| Packet | Layout |
|--------|--------|
| Ping (28 B) | `id` i32 @0, `time` InstantData @4 (`seconds` i64, `nanos` i32), `lastPingValueRaw` i32 @16, `lastPingValueDirect` i32 @20, `lastPingValueTick` i32 @24 |
| Pong (19 B) | `id` i32 @0, `time` InstantData @4, `type` u8 @16 (`0` Raw, `1` Direct, `2` Tick), `packetQueueSize` i16 @17 |
| NetworkTick (8 B) | `tickDurationMicros` i32 @0, `serverTick` i32 @4 |
| SetClientId (4 B) | `clientId` i32 @0 |
| ClientReady (1 B) | bool bits: bit0 `readyForChunks`, bit1 `readyForGameplay` |
| UpdateTime (12 B) | `gameTime` InstantData @0 (`seconds` i64, `nanos` i32), always present |
| ServerDisconnect | null bits u8 @0 (bit0 `reason`), `type` u8 @1 (`0` Disconnect, `1` Crash); variable block @2: [FormattedMessage](06-interface-pages.md#formattedmessage) `reason` |

MouseInteraction layout: `?` (fixed block 44 B, variable block at 52).

## Joining and client stage

The client accepts display/UI packets (including [[UpdatePointDisplay]] and
the trigger-volume overlay packets) only in its Playing stage; they are
rejected during `SettingUp`.

Client side of the setup stage (after authentication):

1. Server sends `WorldSettings` (20) and `ServerInfo` (223).
2. Client sends `RequestAssets` (23), a compressed packet (zstd body) holding
   the list of common assets it lacks; an empty, non-null list is valid. A
   second `RequestAssets` is a protocol error.
3. Client may send `ViewRadius` (32, `i32` blocks; the server uses
   `ceil(value / 32)` chunks).
4. Server sends the asset registries, translations, `WorldLoadProgress` and
   `WorldLoadFinished` (22).
5. Client sends `SetupFinalize` (33, empty). Before `RequestAssets` it is a
   protocol error.

Every setup stage and the play stage have server-side timeouts; in play
(60 s multiplayer, 120 s singleplayer) a client that sends nothing is
disconnected, so `Pong` replies keep an otherwise idle connection alive.

Each `PongType` has its own queue of outstanding `Ping` ids, so the client
answers every `Ping` with one `Pong` per type, echoing `id` and `time`. A
`Pong` with the wrong size (e.g. the 28-byte `Ping` body echoed back), an
invalid `type`, or an id that is not next in that type's queue closes the
connection (observed: QUIC close `0xA` `PROTOCOL_VIOLATION`, no
`ServerDisconnect`).

Server join sequence:

1. `JoinWorld` (104) starts the world transfer.
2. The server waits for both: the spawn chunk loaded, and `ClientReady` with
   `readyForChunks = 1, readyForGameplay = 0` (timeout 30 s, then the join fails).
3. The server then sends, in order: `ViewRadius` (32, value = max view radius
   in chunks x 32), `SetEntitySeed` (160), `SetClientId` (100),
   `SetTimeDilation` (30), `UpdateFeatures` (31), sun settings, post-FX
   settings, gameplay config, `SetUpdateRate` (29), time packets,
   `UpdateWorldMapSettings` (240).

`SetClientId` is sent only by this sequence, so it marks join completion.
`UpdateWorldMapSettings` is also re-sent when map settings change.
`ClientReady` alone does not mean the client is in Playing.

On `ClientReady` with `readyForGameplay = 1`, a player still waiting for
client-ready is sent a teleport to its current position.

## Entity stats (Health, Oxygen, ...)

`UpdateEntityStatTypes` (72), zstd: null bits `u8` @0 (bit0 `types`),
`UpdateType` `u8` @1, then `VarInt` count + entries keyed by `i32`. Each
`EntityStatType`: `u8` null bits, `value f32` @1, `min f32` @5, `max f32` @9,
reset behaviour `u8` @13, `bool` @14, three `i32` offsets @15/@19/@23,
variable block at 27 (the stat id string first). Player `Health` default:
initial 100, min 0, max 100 (`Server/Entity/Stats/Health.json`). Keys are
assigned per server start.

Values arrive in `EntityUpdates` (161) as component `EntityStats` (8):
`VarInt` count, then per stat `i32` key + `VarInt` count + `EntityStatUpdate`s.

`EntityStatUpdate` is polymorphic: a `VarInt` type id, then the subtype body.
Every body starts with `predictable bool` @0.

| Type id | Subtype | Body after `predictable` |
|--------:|---------|--------------------------|
| 0 | Init | `value f32` @1; modifiers map @5 (`VarInt` count, per entry `VarString` key + 6-byte `Modifier`) |
| 1 | PutModifier | `Modifier` @1; `VarString` key @7 |
| 2 | RemoveModifier | `VarString` key @1 |
| 3 | Add | `amount f32` @1 |
| 4 | Set | `value f32` @1 |
| 5 | Minimize | none |
| 6 | Maximize | none |
| 7 | Reset | none |
| 8 | Min | `value f32` @1 (new minimum) |
| 9 | Max | `value f32` @1 (new maximum) |

`Modifier` is 6 bytes: target `u8`, calculation type `u8`, amount `f32`.
One stat can carry several updates in one packet; they apply in order.

**Initial values.** When an entity becomes visible to a viewer, the server
sends one `Init` per stat. A player's own view of itself gets every stat
type; other viewers get only the stat types marked shared (for players, 7 of
13). The player's own Init is part of its spawn record in `EntityUpdates`. That
record also carries inventory and equipment, so the `EntityStats` component can
start about 20 KB after the entity id. Later updates are deltas (`Add`, `Set`, …).

**Observed: drowning.** With the head under water, the player's `Oxygen`
(max 100) drops about 6 per second. When it reaches about -2, `Health` drops
10 per second (max 100). Back in air, `Oxygen` refills at about 25 per second.
In the same session, `Health` stayed at 20 for minutes with no regeneration
updates.

## DamageInfo (112)

Sent to a player that took damage from an entity (hit-direction indicator).
Not compressed. Fixed block 29 bytes, variable block starts at byte 29.

```packet
bound: client
summary: The player was damaged by an entity
columns: Offset | Field Name | Field Type | Null bit | Notes
0  | Null bits                | `u8`       |      | bit0 `damage_source_position`, bit1 `damage_cause`
1  | `damage_source_position` | `Vector3d` | bit0 | 3 × `f64` (x, y, z); zero-filled when absent
25 | `damage_amount`          | `f32`      |      | Damage after reductions
29 | `damage_cause`           | `DamageCause` | bit1 | Inline in the variable block (no offset slot)
```

`DamageCause` (fixed 1, variable block at its byte 9): null bits `u8`
(bit0 `id`, bit1 `damage_text_color`), `id` offset `i32` @1,
`damage_text_color` offset `i32` @5 (relative to its byte 9, `-1` absent),
then VarInt-length UTF-8 strings. `id` is a DamageCause asset id
(`Server/Entity/Damage/*.json`: `Physical`, `Projectile`, `Slashing`,
`Fire`, `Poison`, `Fall`, `Drowning`, ...).

Server behaviour (`DamageSystems.PlayerHitIndicators`): sent only when the
damage source is an entity (`Damage.EntitySource`, which includes
`ProjectileSource` and `EntityEffectSource`) whose ref is still valid and has
a transform, and the damage has a cause. The position is the **source
entity's** position at that moment: for a projectile it is the shooter, for a
DoT effect the entity that applied it. The packet carries **no network id**;
the attacker can only be matched by position against tracked entities.
Environment damage (fall, drowning, suffocation, blocks) sends no
`DamageInfo`.

## PlayAnimation (162)

Starts or stops one animation slot of an entity. Not compressed. Fixed block
6 bytes, variable block starts at byte 14.

```packet
bound: client
summary: Play or stop an animation in one slot of an entity
columns: Offset | Field Name | Field Type | Null bit | Notes
0  | Null bits          | `u8`          |      | bit0 `itemAnimationsId`, bit1 `animationId`
1  | `entityId`         | `i32`         |      | Network id
5  | `slot`             | `u8`          |      | `AnimationSlot`: 0 Movement, 1 Status, 2 Action, 3 Face, 4 Emote, 5 ServerAction
6  | `itemAnimationsId` | `String`      | bit0 | Offset `i32` into the variable block, `-1` absent
10 | `animationId`      | `String`      | bit1 | Offset `i32`, `-1` absent = stop the slot
```

Strings are VarInt-length UTF-8 in the variable block (offsets relative to
byte 14). Sent by `AnimationUtils.playAnimation` / `stopAnimation` to every
player that can see the entity (the entity itself excluded unless
`sendToSelf`). Item/weapon swings carry `itemAnimationsId`; NPC role
animations (`NPCEntity.playAnimation`) never do. NPCs re-send a non-Action
slot only when its animation changes (or when forced); Action is always
re-sent. The server-side `ActiveAnimationComponent` is updated at the same time
but is only sent as a snapshot to new viewers (see
[ActiveAnimations](04-interactions.md#attacking-an-entity)).

## DisplayDebug (114)

Draws a transient debug shape in world space. No acknowledgement.

```packet
bound: client
summary: Draw a debug shape (sphere, cube, cylinder, etc.)
columns: Offset | Field Name | Field Type | Null bit | Notes
0  | Null bits           | `u8`        |        | bit0 `matrix`, bit1 `frustum_projection`, bit2 `text`
1  | `shape`             | `u8`        |        | `DebugShape`
2  | `color`             | `Vector3f`  |        | 3 × `f32`
14 | `time`              | `f32`       |        | Lifetime in seconds
18 | `flags`             | `u8`        |        | `DebugFlags` bitmask
19 | `opacity`           | `f32`       |        |
23 | `matrix` offset     | `i32`       |        | Relative to variable block at byte 35; `-1` absent
27 | `frustum_projection` offset | `i32` |       | Relative to variable block at byte 35; `-1` absent
31 | `text` offset       | `i32`       |        | Relative to variable block at byte 35; `-1` absent
```

Each array: VarInt count + that many `f32`. `text` is a `VarString` (max 4096),
drawn by the `Text` shape.

- `matrix`: 16 floats, row-major (`m00 m01 m02 m03 m10 ... m33`); translation
  is in `m30 m31 m32`.
- `frustum_projection`: also the shape-parameter array for Sector, Disc and
  Donut.

`DebugShape`: `0` Sphere, `1` Cylinder, `2` Cone, `3` Cube, `4` Frustum,
`5` Sector, `6` Disc, `7` Donut, `8` Text.

`DebugFlags` (OR-combined; other bits undefined):

| Bit | Name | Effect |
|----:|------|--------|
| 1 | Fade        | Fade out over lifetime |
| 2 | NoWireframe | No wireframe outline |
| 4 | NoSolid     | No solid surface (`4` alone = wireframe only) |

Shapes are depth-tested (hidden behind blocks). See
[Markers and overlays](10-marker-overlays.md).

## ClearDebugShapes (115)

Empty body. Clears all debug shapes; there is no per-shape removal.

```packet
bound: client
summary: Clear all client debug shapes
```

## Server player list

The tab list. A UUID is 16 bytes: most significant half, then least
significant half, each a **big-endian** `i64` (unlike the little-endian
integers elsewhere).

### AddToServerPlayerList (224)

```packet
bound: client
summary: Add players to the server player list
columns: Offset | Field Name | Field Type | Notes
0 | `players` | ServerPlayerListPlayer[] | `VarInt` count + entries
```

`ServerPlayerListPlayer`, fixed block 45 bytes, variable block at 45:

| Offset | Field Name | Field Type | Null bit | Notes |
|-------:|------------|------------|----------|-------|
| 0  | Null bits         | `u8`     |      | bit0 `worldUuid`, bit1 `livesRemaining`, bit2 `nameColor`, bit3 `username` |
| 1  | `uuid`            | UUID     |      | Player UUID |
| 17 | `worldUuid`       | UUID     | bit0 | Zero-filled when absent |
| 33 | `ping`            | `i32`    |      | |
| 37 | `spectating`      | `bool`   |      | |
| 38 | `livesRemaining`  | `i32`    | bit1 | Zero-filled when absent |
| 42 | `nameColor`       | Color    | bit2 | 3 bytes RGB; zero-filled when absent |
| 45 | `username`        | `VarString` | bit3 | Only variable field, starts at 45 |

### RemoveFromServerPlayerList (225)

```packet
bound: client
summary: Remove players from the server player list
columns: Offset | Field Name | Field Type | Notes
0 | `players` | UUID[] | `VarInt` count + 16-byte UUIDs
```

### UpdateServerPlayerList (226)

```packet
bound: client
summary: Move listed players to another world
columns: Offset | Field Name | Field Type | Notes
0 | `players` | ServerPlayerListUpdate[] | `VarInt` count + 32-byte entries: `uuid` UUID @0, `worldUuid` UUID @16
```

### UpdateServerPlayerListPing (227)

```packet
bound: client
summary: Ping values of listed players
columns: Offset | Field Name | Field Type | Notes
0 | `players` | Map<UUID, i32> | `VarInt` count + entries: UUID (16 B), `i32` ping
```

## Player identity

Entity records in `EntityUpdates` (161) carry only the network id; no
component holds the player's UUID. The `Nameplate` component (type 0) holds the
displayed name as `text`; wire body: null bits `u8` (bit0 `color`), `color`
(3 bytes RGB, zero-filled when absent) @1, then `text` `VarString` @4.
It is sent with the spawn record, i.e. when the entity comes into view, not with
later movement updates (observed: the player's own record carries its username).
UUID and username appear together only in
[[AddToServerPlayerList]] entries. World map player markers
(`PlayerMarkerComponent`) carry `playerId` (UUID) when the server shows
players on the map. Matching a player entity to its UUID therefore goes
through the name.
