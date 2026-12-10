# Interface and Page Packets

## ServerMessage (210)

Server chat and system messages. Player chat reaches other clients through this
packet, not as [[ChatMessage]].

```packet
bound: client
summary: Formatted server chat/system message
columns: Offset | Field Name | Field Type | Notes
0 | `type`         | `u8` | `ChatType`: `0` = Chat
1 | `message`      | bytes | One [FormattedMessage](#formattedmessage); always present (no null bits)
```

## FormattedMessage

Fixed block 40 bytes; offsets are `i32` relative to byte 40, `-1` when absent.
Null bit `a.b` = null-bits byte `a`, bit `b`.

| Offset | Field | Type | Null bit | Notes |
|-------:|-------|------|----------|-------|
| 0  | Null bits 1      | `u8`   |        | bit0-4 bold/italic/monospace/underlined/strikethrough, bit5 `raw_text`, bit6 `message_id`, bit7 `children` |
| 1  | Null bits 2      | `u8`   |        | bit0 `params`, bit1 `message_params`, bit2 `color`, bit3 `link`, bit4 `image` |
| 2  | `bold`           | `bool` | 1.0 | |
| 3  | `italic`         | `bool` | 1.1 | |
| 4  | `monospace`      | `bool` | 1.2 | |
| 5  | `underlined`     | `bool` | 1.3 | |
| 6  | `strikethrough`  | `bool` | 1.4 | |
| 7  | `markup_enabled` | `bool` |     | Always present; enables markup parsing in the text |
| 8  | `raw_text`       | offset | 1.5 | VarString |
| 12 | `message_id`     | offset | 1.6 | VarString, translation id |
| 16 | `children`       | offset | 1.7 | `VarInt` count + `FormattedMessage[]` |
| 20 | `params`         | offset | 2.0 | `VarInt` count + (VarString key, `ParamValue` with type id) |
| 24 | `message_params` | offset | 2.1 | `VarInt` count + (VarString key, `FormattedMessage`) |
| 28 | `color`          | offset | 2.2 | VarString, hex like `#ff5555` |
| 32 | `link`           | offset | 2.3 | VarString |
| 36 | `image`          | offset | 2.4 | `FormattedMessageImage` |

## ChatMessage (211)

Player chat or slash command.

```packet
bound: server
summary: Player chat or slash-command text
columns: Offset | Field Name | Field Type | Notes
0 | Null bits | `u8`        | bit0 `message`
1 | `message` | `VarString` | Max 255 characters; present only when bit0 is set
```

## Notification (212)

Fixed block 2 bytes, offset table 20 bytes, variable block at byte 22.

```packet
bound: client
summary: Server-to-client notification
columns: Offset | Field Name | Field Type | Notes
0  | Null bits                  | `u8`  | bit0 `message`, bit1 `secondary_message`, bit2 `icon`, bit3 `item`, bit4 `tag`
1  | `style`                    | `u8`  | `0` Default, `1` Danger, `2` Warning, `3` Success
2  | `message`                  | `i32` offset | [FormattedMessage](#formattedmessage)
6  | `secondary_message`        | `i32` offset | [FormattedMessage](#formattedmessage)
10 | `icon`                     | `i32` offset | VarString
14 | `item`                     | `i32` offset | [ItemWithAllMetadata](07-inventory-slots.md#itemwithallmetadata)
18 | `tag`                      | `i32` offset | VarString
22 | Variable block             | bytes | Offsets relative to byte 22, `-1` absent
```

## SetPage (216)

Fixed 2 bytes.

```packet
bound: client
summary: Fixed-payload page selection
`page`                          | `u8`   | `Page`, see below
`can_close_through_interaction` | `bool`
```

`Page`: 0 None, 1 Bench, 2 Inventory, 3 ToolsSettings, 4 Map, 5 MachinimaEditor,
6 ContentCreation, 7 Custom, 8 Serverside, 9 Chapters, 10 ChapterRewards,
11 PortalSummon, 12 PortalActive, 13 PortalError.

## CustomPage (218)

Server-authored UI page. zstd-compressed. Variable block at byte 15.

```packet
bound: client
summary: Server-authored custom UI page
columns: Offset | Field Name | Field Type | Notes
0  | Null bits       | `u8` | bit0 `key`, bit1 `commands`, bit2 `event_bindings`
1  | Flags           | `u8` | bit0 `is_initial`, bit1 `clear`
2  | `lifetime`      | `u8` | `0` CantClose, `1` CanDismiss, `2` CanDismissOrCloseThroughInteraction
3  | `key`           | `i32` offset | VarString, page identifier (e.g. a `RespawnPage` variant)
7  | `commands`      | `i32` offset | `VarInt` count + `CustomUICommand[]`
11 | `event_bindings`| `i32` offset | `VarInt` count + `CustomUIEventBinding[]`
15 | Variable block  | bytes | Offsets relative to byte 15, `-1` absent
```

`is_initial=0, clear=0` on an open page updates it in place: the server can
replace parts of it (e.g. `Clear #ElementList` followed by new rows) without
rebuilding the page. The text field keeps focus and its contents. The client
answers these updates with an Acknowledge ([[CustomPageEvent]] type 0), the
same as for initial pages.

`commands` and `event_bindings` take their UI documents and selectors from
[UI documents](#ui-documents) and [Selectors and values](#selectors-and-values).

## CustomHud (217)

HUD overlay, zstd-compressed, server to client. A HUD is identified by
`hudId`; the server removes it by sending `clear=true` with no commands.
HUDs take no client acknowledgement and have no event bindings.

```packet
bound: client
summary: Server-authored HUD overlay update or removal
columns: Offset | Field Name | Field Type | Notes
0  | Null bits | `u8`  | bit0 `commands`
1  | `zOrder`  | `i32` | Little-endian; stacking order
5  | `clear`   | `u8`  | `bool`; `true` removes the HUD (send with no commands)
6  | `hudId`   | `i32` offset | VarString, always present
10 | `commands`| `i32` offset | `VarInt` count + [CustomUICommand](#customuicommand); `-1` when absent
14 | Variable block | bytes | Offsets relative to byte 14
```

The server still uses `CustomHud` for its own HUDs (e.g. `SpectatingHud`,
`hudId` `Spectating`). A proxy-injected `CustomHud` was accepted by the live
client without error but not drawn, even as a byte copy of that spectator HUD.
`UpdateServersideHud` (209, `ServersideUICommand` list) is the planned
replacement but is disabled unless the server sets the system property
`hytale.serverside_ui_preview`.

The server-side UI packets of that preview (`kind` is `UISurfaceKind`: `0`
Page, `1` Hud):

### ExecuteServersideUICommand (207)

```packet
bound: server
summary: Client runs a command of a server-side page/HUD
columns: Offset | Field Name | Field Type | Notes
0  | Null bits    | `u8`  | bit0 `param`
1  | `kind`       | `u8`  | `UISurfaceKind`
2  | `id`         | `i32` offset | `VarString`, max 128
6  | `commandId`  | `i32` offset | `VarString`, max 128
10 | `param`      | `i32` offset | `VarInt` type id + `UIDataValue`; `-1` when absent
14 | Variable block | bytes | Offsets relative to byte 14
```

### NotifyServersideUIPropertyChanged (206)

```packet
bound: server
summary: Client reports a changed property of a server-side page/HUD
columns: Offset | Field Name | Field Type | Notes
0  | Null bits      | `u8`  | bit0 `newValue`
1  | `kind`         | `u8`  | `UISurfaceKind`
2  | `id`           | `i32` offset | `VarString`, max 128
6  | `propertyName` | `i32` offset | `VarString`, max 128
10 | `context`      | `i32` offset | `VarString`, max 128
14 | `newValue`     | `i32` offset | `VarInt` type id + `UIDataValue`; `-1` when absent
18 | Variable block | bytes | Offsets relative to byte 18
```

### RegisterServersideGlobalResources (237)

```packet
bound: client
summary: Register global resource files for server-side UI
columns: Offset | Field Name | Field Type | Notes
0 | `filePaths` | `VarString[]` | `VarInt` count (max 256) + strings
```

### UnregisterServersideGlobalResources (265)

```packet
bound: client
summary: Unregister global resource files of server-side UI
columns: Offset | Field Name | Field Type | Notes
0 | `filePaths` | `VarString[]` | Same body as [[RegisterServersideGlobalResources]]
```

## CustomUICommand

One entry of a [[CustomPage]] or [[CustomHud]] `commands` list. Commands
append documents, set properties, clear containers and so on, addressed by
[selectors](#selectors-and-values).

## UI documents

Append commands name documents by path relative to `Common/UI/Custom/`, for
example `Pages/ItemRepairPage.ui`, `Pages/Fields/TextRow.ui` or
`Common/TextButton.ui`. The client ships these files in its asset archive
under `Common/UI/Custom/` (166 `.ui` files). `Common/Common.ui` holds shared
templates such as `@Container`, `@DecoratedContainer`, `@HeaderSearch`,
`@TextField`, `@NumberField` and `@TextButton`.

Path documents may import `Common.ui` relatively:

```
$C = "../Common.ui";
```

Inline documents (AppendInline) that do the same fail. Observed: an AppendInline
document importing `$C = "../Common.ui"` makes the client report
`Failed to parse or resolve document for Custom UI AppendInline command. Selector:`
and disconnect. The server only sends inline documents with plain elements,
for example its spectator HUD:

```
Group { Anchor: (...); LayoutMode: Left; Label { Text: ...; Style: (...); } }
```

## Selectors and values

Selectors that work:

- `#Id`: element with that id
- `#A #B`: descendant chain
- `#List[i]`: child index
- index on an id'd container's children, even when the child has no id. After
  inserting two row documents before `#ElementList` inside `#Content`,
  `#Content[1] #Input` addresses the first row's input.

Property set path is `selector.Property`, for example `.Text`, `.TextSpans`,
`.ItemId`, `.Value` or `.Visible`.

Events:

- A ValueChanged binding (type 5) on a text field fires on every keystroke.
- Binding data values of the form `"@Key": "#Sel.Value"` are replaced by the
  element's current value when the event fires. They also work on click
  bindings, where the click then carries the field value.
- Text field values arrive as JSON strings; NumberField values as JSON numbers.
- Activating events also carry `"ShiftHeld": false|true`.

## CustomPageEvent (219)

Client reply to a [[CustomPage]].

```packet
bound: server
summary: Acknowledge/data/dismiss event
columns: Offset | Field Name | Field Type | Notes
0 | Null bits | `u8`        | bit0 `data`
1 | `type`    | `u8`        | `0` Acknowledge, `1` Data, `2` Dismiss
2 | `data`    | `VarString` | JSON; present only when bit0 is set
```

### Example: item repair page (observed)

A repair kit's **Secondary** chain (`interaction_type` 1, one entry: the
kit's secondary root, state 0) makes the server send a [[CustomPage]] whose
key contains `ItemRepairPage`. Its commands list every damaged repairable item
in the player's armor, hotbar, utility, storage and backpack, sorted by
durability ratio, as `#ElementList[i] #Icon.ItemId` (`{"0": "<item id>"}`)
and `#ElementList[i] #Durability.Text` (`{"0": "N%"}`).

Client sequence observed:

1. On page arrival: Acknowledge (`00 00`).
2. Choice: Data (`01 01` + VarString `{"Index":"<i>","ShiftHeld":false}`;
   `Index` is a string holding the element number).
3. Server: [[ServerMessage]] `server.general.repair.<outcome>`
   (`successful` on success), [[SetPage]] `00 00` (page closed), inventory
   update (kit consumed, item durability = new max).
4. Client: Acknowledge (`00 00`) then Dismiss (`00 02`).

The repair works without any window open and without the real client
(page events sent by a headless session are accepted).

## DismissServersidePage (527)

Client request to close the active server-side page.

```packet
bound: server
summary: Close the current server page
columns: Offset | Field Name | Field Type | Notes
0 | `id` | `VarString` | Page id, max 128 characters
```

The server ignores it when no server-side page is open, the id does not match,
or the page lifetime is `CantClose`.

## Page state

At most one server page is active. A new [[SetPage]] / [[CustomPage]] replaces
it.

Page events are not checked against the block that opened the page: a page
opened by a block interaction (e.g. the bed's respawn-point naming page) can
still be submitted from any distance; only the page's own handler validates
(the bed page re-checks the owner and the name, 1–32 characters). Block
windows, by contrast, are closed beyond 7 blocks ([[CloseWindow]]).


## Teleporter settings page (observed)

Opening a teleporter pad (Use) sends a `CustomPage` with key
`com.hypixel.hytale.builtin.adventure.teleporter.page.TeleporterSettingsPage`:
`Append Pages/Teleporter.ui`, then `Set` commands:

| Selector | Data |
|---|---|
| `#WarpDropdown.Entries` | `{"0": [{"Label": <text or {"MessageId": ...}>, "Value": "<warp id>"}, ...]}`; first entry is "no warp" with value `""` |
| `#WarpDropdown.Value` | current destination warp id |
| `#NewWarp.PlaceholderText` | generated name suggestion (`{"MessageId": "wordlists.runes.<word>"}`) |
| `#NewWarp.Value` | the pad's own warp name |

Entry values are warp ids (the warp name lower-cased), not list indices; the
label keeps the original case. The Save button binding is
`{"@NewWarp": "#NewWarp.Value", "@Warp": "#WarpDropdown.Value"}`, so the
client's Data event carries the chosen destination as its warp id string.
Warp ids are server-wide (one map, no owner prefix; the warp stores its
creator separately).

Observed: on the live server the dropdown listed only some of the server's
warps (warps the player had travelled through); the reference server source
lists every warp of the current world.
