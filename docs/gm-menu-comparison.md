# Web GM Tool vs. InfiniteLoop's In-Game Menus

**Use the web GM tool to administer multiple player accounts, manage the server, or apply a complete character build. Use AscNet Menu to build your own roster as you play:** grant a specific resource, upgrade one character or piece of gear, then choose what to equip in the game. Web edits usually target one selected account at a time; multi-account administration does not mean that **MAX ALL** affects every player.

This comparison covers the dashboard and the player-facing **AscNet Menu** for the [InfiniteLoop build supported by the README][build]. AscNet Menu runs server commands from the current game session. The separately named **GM Menu** restores the client's debug panel; it is not the menu that runs the character and equipment commands below. See [In-game menus and tools](#in-game-menus-and-tools) for both entry points.

## Accounts, database, and server

| Feature | In-game AscNet Menu | Web GM tool |
| --- | --- | --- |
| Account targeting | Most commands act on the signed-in character roster or player account. They follow server chat-command permissions. Guild values and War Zone damage scoring have wider scopes, noted below. | Search, sort, and page player accounts by UID or username, then select a UID for editing. The web session and game login are separate. |
| Account lifecycle | No account management panel. | Delete a player account. Password reset is disabled; there is no account creation action. See the [account deletion notes][workflow] for linked accounts. |
| MongoDB health | No database dashboard. **Save now** and **Reload equipment** are session operations. | Check database health and history, refresh status, and use Launcher discovery or a configured MongoDB connection. |
| Game and SDK services | No process controls or general config editor. | With [Server Management][server] enabled: check SDK/game health, start or stop a supported local runtime, view live logs, and edit server configuration while stopped. |
| Applying edits | Supported commands run against the online session and can push changes to the client. Some actions require reopening a screen or relogging. | Edits persisted data in MongoDB. Follow the [quick start][quick-start] and make player edits before logging into the game so an active session does not overwrite them. |
| Language and search | Localized menu and supported ID lookups use the client's language and catalog. Some command fields still take numerical IDs. | English and Chinese dashboard and resource catalogs; switching them does not change the player's saved client region. |

## Player levels, profile, and cosmetics

| Feature | In-game AscNet Menu | Web GM tool |
| --- | --- | --- |
| **Commandant / Commander Level** | **Set level** or **Max level** (`/level`); lowering the level forces a logout. | Edit the selected player's Commander Level directly. Setting it resets Honor Level to 1 and clamps excess EXP. |
| **Honor Level and EXP** | No dedicated Honor Level or exact profile EXP control. | Edit Honor Level at the Commander level cap; edit the shared Commander/Honor EXP balance within the applicable limits. |
| Profile fields and support character | No dedicated nickname, gender, likes, or support-character commands. | Edit name, gender, and likes; choose the support character in Character Management. |
| Account currencies | **Grant Black Cards** (`/bc`) adds to the current balance. Other item-backed balances use the applicable item commands. | Set Cogs, Serum, Black Cards, and Rainbow Cards to exact totals in Player Profile. Balance changes do not grant recharge or spending progress. |
| Portraits and frames | **Unlock** grants one or all grantable entries of the portrait kind, including frames. It does not choose what to equip. | Pick and equip a player portrait or frame, granting missing entries as needed; clear the frame if desired. |
| Profile background vs. home scene | **Unlock all home scenes** (`/scene unlock all`) grants supported scene backgrounds. This is a home-scene action. | Pick and apply a profile background; no equivalent bulk home-scene unlock. |
| Medals, nameplates, chat boards | **Unlock** one entry or all entries of the selected kind, using server grant rules. | Select and equip entries in Player Profile; the picker grants missing entries as needed. Medals and nameplates can also be unequipped. |
| Chat emojis and score titles | **Unlock** one or all of the selected kind. | Unlock selected or all available emojis or score titles; titles can be upgraded to their highest configured quality without earning a score. |
| Character and weapon coatings | **Unlock coatings** for a character; **Unlock all coatings** covers owned characters and catalog weapon coatings. Unlocking is separate from equipping. | Character Management can select body coating, character head portrait, and weapon coating separately. **MAX ALL** applies the highest-quality configured body and compatible weapon coatings and a matching character portrait where supported. The character portrait is separate from the account's profile portrait. |

## Characters, equipment, and CUBs

| Feature | In-game AscNet Menu | Web GM tool |
| --- | --- | --- |
| Add characters | **Add character** or **Add all characters** to grant missing ownable characters. | Browse the owned roster and add an available character individually. Bulk **MAX ALL** also adds missing characters with complete build data. |
| Character stats and skills | **Set one stat** edits level, grade, evolution quality (rank), stars, awakening, or trust. **Set skill level** edits an unlocked base skill with server cap checks. | Edit character level/EXP, grade, evolution quality and stars, trust, liberation, normal skills, and enhanced skills. |
| **Max out** for a character or `all` | Raises owned character progression (including eligible skills and liberation) without replacing equipped gear or choosing coatings or a portrait. It can unlock evolution portrait rewards. | No identical progression-only batch action. Use individual edits to keep the build, or **MAX ALL** for a full build. |
| **Max out and wear recommended gear** | Adds the recommended weapon and memories to the max-character action. Reuses owned copies when available; missing copies are granted at **level 1**. Does not change gear levels or resonances. | **MAX ALL** equips a recommended weapon and six memories and upgrades them as part of the build. The two menus need not choose the same recommendation. |
| **MAX ALL** build and scope | Character max, gear upgrades, resonance, coatings, and CUB upgrades are separate operations. `all` on character max only targets owned characters. | Available for one owned character or the eligible roster of the selected account. **Replaces** the character's equipped weapon and memories rather than returning the old copies to the bag. Applies level, breakthrough, configured resonances, eligible hypertune and weapon Harmony, cosmetics, and a maxed recommended CUB when available. Does not max the player profile, inventory, dorm, or activity progress. |
| Grant weapons and memories | **Add equipment** grants one template. **Add all equipment** adds a level-1 copy of each missing template to the bag, without equipping, enhancing, breaking through, or adding resonance. | Add selected weapon and memory templates to the bag; ownership and equipment assignment are separate. |
| Browse, inspect, and assign gear | **List equipment** (weapons, memories, or all) and **Inspect equipment** show owned records. Equip custom gear through the normal game screen, or use the recommended-gear action. | Search and inspect owned gear. In Character Management, choose compatible weapons and memories by slot; swap or transfer gear and remove memories from slots. |
| Individual enhancement | **Set level** or **Set breakthrough** for one record or a group of worn gear. `level … max` also maximizes breakthrough; `breakthrough … max` alone does not maximize level. | Edit breakthrough, level, and EXP on individual weapons and memories. |
| Gear **Max out** | **Max out** for gear maximizes level/breakthrough, raises eligible weapon Overrun, and hypertunes eligible **already-resonated** memory slots. It does not create resonances or select an Overrun suit. `all` targets **worn gear**, not the whole bag; `c<ID>` targets one character's worn gear. | Use individual gear controls to keep the same pieces; character **MAX ALL** instead replaces those pieces with the prescribed build. |
| Resonance and hypertune | **Clear resonance** or set **attribute**, **skill**, or **weapon skill** resonance by record and slot, with applicable character binding. Eligible hypertune is part of the gear max action above. | Choose effects and character bindings in the weapon and memory editors, add or remove individual resonances, and manage supported memory hypertune slots. |
| Weapon Harmony / Overrun | **Set overrun level** or **Set overrun suit** for supported weapons. | Set Harmony level and choose or clear the suit; the picker shows corresponding equipped memories. **MAX ALL** uses the recommended suit by default, when specified. |
| Remove or reload gear | **Remove duplicate weapons** prunes only eligible uninvested duplicates; worn, locked and preset gear is protected. **Reload equipment** reloads saved character data into the game session. | Delete an unequipped weapon or memory, or clear matching unequipped records by keyword. No live-session reload command. |
| CUB browse and grant | **List cubs** (owned or templates) and **Add cub** (one template or all missing ones). | Browse owned CUBs and their details; grant selected templates. |
| CUB progression and skills | Set CUB **level** (optionally overclock), **quality**, or **skill level**, or **Max out** one or all owned CUBs. | Edit level/EXP, breakthrough, quality/stars and skill levels; choose the active and equipped passive skills. Recommended CUBs are also built by character **MAX ALL**. |
| CUB assignment and cleanup | Assign CUBs through normal gameplay. No corresponding command to delete selected CUB records. | Assign, transfer or swap compatible CUBs from Character Management; delete one or clear matching unequipped CUBs. |

For a custom build, check the [resonance warning in the README][resonance-warning] before adding skill-level bonuses. Web **MAX ALL** uses stat-only memory resonance by default and reserves full-garrison Border Pact bonuses by default. It does not fill Border Pact or Awareness garrisons.

## Inventory and dorm furniture

| Feature | In-game AscNet Menu | Web GM tool |
| --- | --- | --- |
| Add items | **Add item** takes an ID and a quantity. **Add every item** grants across the catalog using server batch limits; `max` works on the batch action. In this build the single-item form accepts `max` in the UI but does not fill the stack. | Search the catalog and enter quantities for several selected items in one request. Grants increment stock subject to catalog limits. No grant-every-item action. |
| Browse and set item totals | Use the game inventory to inspect holdings; the grant action is not an exact-total editor. | Search and sort stored items and set an existing stack to an exact total. Protected base item IDs are excluded from Item Management; the supported core balances are edited in Player Profile. |
| Clear and reset items | **Clear item** or **Clear all items** removes balances. **Reset item** or **Reset all items** restores the server's configured defaults. | Delete a stack or clear matching unprotected items across pages; a blank keyword clears all eligible items. No restore-defaults action. |
| Special item handling | A grant for a mapped weapon-coating ticket unlocks the coating rather than adding a bag item. | Mapped coating tickets permanently unlock their weapon coating; batch-expiring items show unexpired stock and edits account for the expiry batches. These edits do not count as in-game spending. |
| **Add furniture** | Choose **one furniture ID** and a count. The server uses its furniture reward entry and dorm storage cap. Adds items to storage, not to rooms; no stat or bonus picker. | Add selected pieces, all pieces in a selected furniture set, or furniture from selected dorm templates. Choose automatic or custom Beauty, Comfort and Utility values and additional attributes at grant time. |
| Furniture catalog and cleanup | No furniture-wide grant or inventory cleanup command. Use the normal dorm UI for placement. | Browse instances, sets, stats and bonuses; delete eligible instances or **Clear Unused**. **Unlock all replaces furniture inventory and unlock records** and assigns basic furniture to existing rooms; it is not an additive grant. |

## Stages, guild, and game modes

| Feature | In-game AscNet Menu | Web GM tool |
| --- | --- | --- |
| Clear one stage | **Clear stage** creates a three-star record for a valid stage with no saved record and can trigger related hidden-stage unlocks. It is not normal battle settlement. | Browse recorded stages, add one or more missing raw completion records, or delete individual records. Adding records does not replay battle settlement, grant rewards, or synchronize separate activity state. |
| Stage bulk changes | **Clear all main stages** replaces the saved stage-record map with three-star records in the command's main-stage ID range. It can discard records outside that range. | **Clear** in Stage Management deletes all stored raw stage records for the selected account, regardless of filter, without resetting separate activity state. |
| Guild resources and level | **Add to a guild value**, **Set a guild value**, and **Raise guild level** act on the caller's guild. Supports contribution, EXP, beacon and merit. Guild level is distinct from member rank. | No guild-resource, guild-level, or member-rank editor. Inventory balance changes are not guild grants. |
| War Zone tiers and zones | **List tiers**, **Set tier**, **List zones**, **Set zone**, **Set zone by AreaId**, and **Automatic zone**. Tier/zone changes can reset the player's current War Zone records. | No War Zone tier, zone, or personal record editor; raw stage edits preserve separate War Zone state. |
| War Zone difficulty and personal reset | **Enemy level fluctuation** adjusts the player's setting. **Reset War Zone** resets personal tier, zone and fluctuation/progress, not the install-wide damage setting. | No equivalent mode control. |
| War Zone damage scoring | **Set damage score (all players)** and **Reset damage score (all players)** change install-wide damage scoring for new fights through the server command. | No equivalent scoring control; the server config editor handles `config.json`, not this separate scoring override. |
| Phantom Pain Cage tier, attempts, and Codex | **List tiers**, **Set tier**, **Reset challenge attempts**, **Set challenge attempts** (the number used), and **Reset codex scores**. | No equivalent tier, attempts, or Codex reset controls; stage edits do not reset them. |
| Pain Cage Intensive Battle | Show current selection, list and select bosses, list and select weaknesses, or reset to the weekly default. | No equivalent controls; player edits preserve the selection and do not recalculate Intensive Battle scores. |
| Arena Forge | Separate in-game screen for presets, random encounters, encounter composition, sharing codes, and personal bests. Its `/arenaforge`/`/af` commands are outside the AscNet Menu cards. | No Forge editor; web player and stage edits preserve the Forge records. |
| Other activities and rewards | Stage/item commands do not substitute for playing and settling unrelated activities. | Profile, item, and raw stage edits do not replay gameplay events, reset activity claims, or recalculate mode scores. See the [detailed workflow notes][workflow] for examples. |

## In-game menus and tools

| Entry or action | In-game behavior | Web GM tool |
| --- | --- | --- |
| **AscNet Menu** (`Ctrl+Shift+M`) | The Launcher-provided menu for server chat commands, also available from the main screen's second menu when the mod is enabled. Its forms build the commands and show server replies. | Separate browser dashboard; does not run the menu's chat commands. |
| **Save now** | `/save` persists the current session. | Edits write to MongoDB as they are submitted; the dashboard cannot flush an active game's session. |
| **Show server help** | `/help` lists commands or shows help for one command. The chat interface can expose aliases and forms not shown in the menu. | See the [Detailed User Guide][guide] for dashboard operation. |
| **GM Menu** (`Ctrl+Shift+D`) | Separate client debug panel restored by the `gm-menu` mod, including an AscNet Lua reload utility. The inherited debug actions depend on the client build; actions requiring stripped APIs or unsupported server requests may fail. | No equivalent client debug panel or Lua reload utility. |

References: [AscNet Menu action spec][spec], [InfiniteLoop server command implementations][commands], [InfiniteLoop client mod guide][mods], and the [web GM Tool README][guide].

[build]: https://github.com/reiserFSs/InfiniteLoop/tree/a0339e19682eddc953c1ef313924c5fe58d8bee0
[spec]: https://github.com/reiserFSs/InfiniteLoop/blob/a0339e19682eddc953c1ef313924c5fe58d8bee0/Mods/ascnet-menu/XAscNet/XAscNetMenuSpec.lua
[commands]: https://github.com/reiserFSs/InfiniteLoop/tree/a0339e19682eddc953c1ef313924c5fe58d8bee0/AscNet.GameServer/Commands
[mods]: https://github.com/reiserFSs/InfiniteLoop/blob/a0339e19682eddc953c1ef313924c5fe58d8bee0/Mods/README.md
[guide]: ../README.md#detailed-user-guide
[quick-start]: ../README.md#quick-start-for-ascnet-launcher-users
[workflow]: ../README.md#login-and-basic-workflow
[server]: ../README.md#server-management
[resonance-warning]: ../README.md#pgr-gm-tool
