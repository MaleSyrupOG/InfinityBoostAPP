---
stepsCompleted: [1, 2, 3, 4, 5]
status: complete
completedAt: '2026-03-04'
inputDocuments:
  - addon/_bmad-output/planning-artifacts/prd.md
  - addon/_bmad-output/planning-artifacts/architecture.md
  - addon/OblivionAdTools Analysis InfinityBoost.pdf
---

# UX Design Specification — InfinityBoost Tools

## 1. Design Principles

1. **Efficiency First**: Advertisers use this addon hundreds of times per day. Every interaction must be optimized for speed.
2. **InfinityBoost Branding**: Consistent use of brand color (`|cff00d4ff` — cyan/teal), IBLogoNew icon, "IB" prefix.
3. **WoW-Native Feel**: Use StdUi for all windows — looks like a natural part of the WoW UI, not a foreign overlay.
4. **Information Density**: Show relevant data at a glance. Tables with color-coded status, real-time counters, formatted gold.
5. **Error Prevention**: Validate before execution. Char count indicators, gold balance checks, mailbox status.

## 2. Color System

| Usage | Color Code | Hex | Description |
|-------|------------|-----|-------------|
| Brand Primary | `\|cff00d4ff` | #00d4ff | InfinityBoost cyan — used in titles, highlights |
| Ready / Success | `\|cff00ff00` | #00ff00 | Green — macro ready, invite joined, send success |
| Warning | `\|cffffff00` | #ffff00 | Yellow — cooldown active, invited pending, char count 200-255 |
| Error / Danger | `\|cffff0000` | #ff0000 | Red — error, declined, char count >255, send failed |
| Neutral | `\|cff888888` | #888888 | Gray — waiting, disabled, placeholder text |
| Offline | `\|cffff8800` | #ff8800 | Orange — player offline |
| Gold | `\|cffffd700` | #ffd700 | Gold amount display |
| Silver | `\|cffc0c0c0` | #c0c0c0 | Silver amount display |
| Copper | `\|cffb87333` | #b87333 | Copper amount display |

## 3. Window Specifications

### 3.1 Main Macro Window (IBMacros)

```
┌─────────────────────────────────────────────────────────┐
│ [IBLogo] InfinityBoost Macros                    [X]    │
├─────────────────────────────────────────────────────────┤
│ ┌───┬─────────────────────┬─────┬────┬──────┬────┬────┐│
│ │ ● │ Text                │Chars│Chan│ Test │Send│Main││
│ ├───┼─────────────────────┼─────┼────┼──────┼────┼────┤│
│ │ 🟢│ WTS M+ 10-15 all... │ 185 │ T+S│[Test]│[Go]│ (●)││
│ │ ⏳│ WTS HC Raid carry...│ 210 │ T  │[Test]│[Go]│ ( )││
│ │ 🟢│ WTS Leveling 80-90..│ 142 │ S  │[Test]│[Go]│ ( )││
│ │ 🔴│ WTS Achievement...  │ 267 │ T  │[Test]│ -- │ ( )││
│ └───┴─────────────────────┴─────┴────┴──────┴────┴────┘│
│                                                         │
│ [Add] [Edit] [Delete] | [Import] [Export] [Sync] [Cfg]  │
├─────────────────────────────────────────────────────────┤
│ Ready | Today: 47 sent | Total: 1,283                   │
└─────────────────────────────────────────────────────────┘
  Size: 910x550 | Draggable | Position saved per-character
```

**Column Details:**
- **Status (20px)**: Green circle = ready, spinning = cooldown, red = error (>255 chars)
- **Text (400px)**: Preview of resolved macro. Tooltip shows full text on hover.
- **Chars (50px)**: Character count. Green <200, yellow 200-255, red >255.
- **Channel (80px)**: "T" for Trade, "S" for Service, "T+S" for both.
- **Test (80px)**: Button — executes `print()` locally (dry run).
- **Send (80px)**: Button — sends to real chat channel. Disabled if >255 chars.
- **Main (60px)**: Radio button — selects which macro the keybind executes.

### 3.2 Macro Editor Window

```
┌─────────────────────────────────────────┐
│ Add Macro / Edit Macro           [X]    │
├─────────────────────────────────────────┤
│ Local Variables:                         │
│ ┌─────────────────────────────────────┐ │
│ │ local ach = GetAchievementLink(123) │ │
│ │ local item = select(2,GetItemInfo(  │ │
│ │   207003))                          │ │
│ └─────────────────────────────────────┘ │
│                                         │
│ Macro Text:           [Insert Variable] │
│ ┌─────────────────────────────────────┐ │
│ │ WTS M+ 10-15 all dungeons |        │ │
│ │ ..ach.. | Gold only | /w me        │ │
│ └─────────────────────────────────────┘ │
│                                         │
│ Channel: [Trade ▼] [✓Trade] [✓Service]  │
│ Cooldown: ──●────────── 60s             │
│                                         │
│ Preview:                                │
│ ┌─────────────────────────────────────┐ │
│ │ WTS M+ 10-15 all dungeons |        │ │
│ │ [Keystone Hero: Season 1] | Gold    │ │
│ │ only | /w me                        │ │
│ └─────────────────────────────────────┘ │
│ Characters: 185/255 ████████████░░░     │
│                                         │
│            [Save]    [Cancel]           │
└─────────────────────────────────────────┘
  Size: 450x400 | Draggable | Position saved
```

**Character Counter Colors:**
- Green bar: 0-199 characters
- Yellow bar: 200-255 characters
- Red bar: >255 characters (Save disabled)

### 3.3 Group Inviter Window

```
┌─────────────────────────────────────────┐
│ [IBLogo] Group Inviter           [X]    │
├─────────────────────────────────────────┤
│ Paste names (one per line):             │
│ ┌─────────────────────────────────────┐ │
│ │ PlayerOne                           │ │
│ │ PlayerTwo-Ragnaros                  │ │
│ │ PlayerThree                         │ │
│ └─────────────────────────────────────┘ │
│ [Parse & Invite] [Pause] [Cancel]       │
│                                         │
│ Progress: 8/12 joined                   │
│ ┌──────────────┬──────────┬───────────┐ │
│ │ Name         │ Status   │ Time      │ │
│ ├──────────────┼──────────┼───────────┤ │
│ │ PlayerOne    │ ✓ Joined │ 0:02      │ │
│ │ PlayerTwo    │ ✓ Joined │ 0:04      │ │
│ │ PlayerThree  │ ⏳Invited │ 0:05      │ │
│ │ PlayerFour   │ ✗Declined│ 0:06      │ │
│ │ PlayerFive   │ ◉Offline │ 0:07      │ │
│ └──────────────┴──────────┴───────────┘ │
│ [Reinvite Failed]                       │
└─────────────────────────────────────────┘
  Size: 450x400
```

### 3.4 Buyer Whisperer Window

```
┌─────────────────────────────────────────┐
│ [IBLogo] Buyer Whisperer         [X]    │
├─────────────────────────────────────────┤
│ Default Template:                       │
│ ┌─────────────────────────────────────┐ │
│ │ Hi {buyer}, your boost is ready!    │ │
│ │ Invite sent from {booster}. /w!     │ │
│ └─────────────────────────────────────┘ │
│ ℹ Format: name or name:custom message   │
│                                         │
│ Buyers:                                 │
│ ┌─────────────────────────────────────┐ │
│ │ BuyerOne                            │ │
│ │ BuyerTwo:Your M+ run starts now!    │ │
│ └─────────────────────────────────────┘ │
│ [Start] [Cancel]                        │
│                                         │
│ ┌──────────┬────────┬─────────────────┐ │
│ │ Name     │ Status │ Message Sent    │ │
│ ├──────────┼────────┼─────────────────┤ │
│ │ BuyerOne │ ✓ Sent │ Hi BuyerOne,... │ │
│ │ BuyerTwo │ ⏳Sending│                │ │
│ └──────────┴────────┴─────────────────┘ │
└─────────────────────────────────────────┘
  Size: 450x400
```

### 3.5 Mail Sender Window

```
┌─────────────────────────────────────────┐
│ [IBLogo] Gold Mail Sender        [X]    │
├─────────────────────────────────────────┤
│ Paste name:amount (one per line):       │
│ ┌─────────────────────────────────────┐ │
│ │ PlayerOne:50000                     │ │
│ │ PlayerTwo:100k                      │ │
│ │ PlayerThree:25,000                  │ │
│ └─────────────────────────────────────┘ │
│ Total: 175,000g | Available: 1,200,000g │
│ ⚠ Mailbox must be open!                │
│ [Send All]                              │
│                                         │
│ ┌──────────────┬──────────┬───────────┐ │
│ │ Recipient    │ Amount   │ Status    │ │
│ ├──────────────┼──────────┼───────────┤ │
│ │ PlayerOne    │ 50,000g  │ ✓ Sent    │ │
│ │ PlayerTwo    │ 100,000g │ ⏳Sending  │ │
│ │ PlayerThree  │ 25,000g  │ Waiting   │ │
│ └──────────────┴──────────┴───────────┘ │
└─────────────────────────────────────────┘
  Size: 450x350
```

### 3.6 Mail Log Window

```
┌───────────────────────────────────────────────────────┐
│ [IBLogo] Mail Log                              [X]    │
├───────────────────────────────────────────────────────┤
│ Search: [________________] [All Chars ▼]              │
│ ┌────────────┬──────────┬──────────┬────────┬───────┐ │
│ │ Date       │ From/To  │ Subject  │ Gold   │ Items │ │
│ ├────────────┼──────────┼──────────┼────────┼───────┤ │
│ │ 03/04 14:22│ →Player1 │ IB Payout│500,000g│       │ │
│ │ 03/04 13:10│ ←Player2 │ Thanks!  │ 50,000g│ 1     │ │
│ └────────────┴──────────┴──────────┴────────┴───────┘ │
│ [Clear Character Log] [Clear All]                     │
└───────────────────────────────────────────────────────┘
  Size: 700x450
```

### 3.7 Trade Log Window

```
┌───────────────────────────────────────────────────────┐
│ [IBLogo] Trade Log                             [X]    │
├───────────────────────────────────────────────────────┤
│ Total In: 2,500,000g | Out: 1,800,000g | Net: +700k  │
│ Search: [________________]                            │
│ ┌────────────┬──────────┬────────┬────────┬─────────┐ │
│ │ Date       │ With     │ Gold In│Gold Out│ Items   │ │
│ ├────────────┼──────────┼────────┼────────┼─────────┤ │
│ │ 03/04 15:00│ Player1  │500,000g│        │ 2 items │ │
│ │ 03/04 14:30│ Player2  │        │100,000g│         │ │
│ └────────────┴──────────┴────────┴────────┴─────────┘ │
└───────────────────────────────────────────────────────┘
  Size: 700x450
```

### 3.8 Gold Panel

```
┌─────────────────────────────────────┐
│ [IBLogo] Gold Panel          [X]    │
├─────────────────────────────────────┤
│  CharacterName - RealmName          │
│  1,234g 56s 78c                     │
└─────────────────────────────────────┘
  Size: 250x100
```

## 4. Interaction Patterns

### 4.1 Minimap Button
- **Left-click**: Open/toggle main macro window
- **Right-click**: Dropdown menu with all modules (Macros, Inviter, Whisperer, Mail, Mail Log, Trade Log, Gold)

### 4.2 Macro Workflow
1. Open macro panel (`/ib macro` or minimap click)
2. Click "Add Macro"
3. Write localvars (or use "Insert Variable")
4. Write macrotext with `..variable..` placeholders
5. Select channel(s)
6. Set cooldown
7. Check preview — verify links resolve, char count OK
8. Save
9. Set as Main Macro (radio button)
10. Press keybind → macro sent, cooldown starts

### 4.3 Error States
- **Macro >255 chars**: Red char counter, Send button disabled, keybind disabled
- **Lua error in localvars**: Red error text in preview, macro compilable but flagged
- **Mailbox closed**: Send All button disabled, warning label shown
- **Insufficient gold**: Send All button disabled, total shown in red
- **Group full**: Inviter pauses automatically, notification shown
- **BNet sync failed**: Error message in chat, retry available

## 5. Accessibility

- All windows closeable via ESC key (standard WoW behavior)
- Tooltips on all buttons and status icons explaining their function
- Keyboard-navigable via Tab between fields in editor
- Color coding supplemented with text labels (not color-only)
