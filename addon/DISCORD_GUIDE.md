# 📘 InfinityBoost Tools — Addon Guide

## 📥 Installation

1. Download `InfinityBoostTools-v1.0.0.zip`
2. Extract the `InfinityBoostTools` folder to:
```
World of Warcraft/_retail_/Interface/AddOns/
```
3. Restart WoW or type `/reload`
4. You'll see a minimap button and a message: **IB v1.0.0 loaded**

> ⚠️ **The addon is locked until you verify your character.** Follow the steps below.

---

## 🔐 Character Verification (Required)

### Step 1 — Generate Token (In WoW)
Type in chat:
```
/ib verify
```
A dialog opens with a copyable command. Press **Ctrl+A** then **Ctrl+C** to copy it.

### Step 2 — Verify in Discord
Paste the command in any Discord channel:
```
/verify-character IBV-YourName-YourRealm-EU-Horde-xxxxxxxxxx
```
The bot responds with an **unlock code**.

### Step 3 — Unlock (In WoW)
Type the unlock command from the bot:
```
/ib unlock IBOK-xxxxxxxxxx-1234567890
```
✅ **Done!** All addon features are now unlocked permanently.

---

## 💰 Set Payment Alt (Optional)

If you want gold payouts sent to a **different character** than your main:
```
/set-payment-alt name:BankAlt realm:YourRealm
```
To clear it (payouts go back to main):
```
/set-payment-alt
```
To check your current setup:
```
/my-character
```

---

## 🎯 For Advertisers

### Macro Manager
```
/ib macro
```
Create, edit, and send advertising macros with dynamic variables like achievement links, item links, and player info.

**Key features:**
- `..pname..` inserts your character name
- `..realm..` inserts your realm
- `..ach..` inserts achievement links (with IDs)
- Multi-channel sending (Trade + Services at once)
- Cooldown timer per macro
- Macro rotation (sequential or random)
- BNet sync to share macros with team

### Import Price List from Discord
When an admin runs `/macro-export` in Discord, you get an import string.
```
/ib pricelist
```
Paste the string → click **Import** → choose **Replace** or **Append** → macros with updated prices appear in your list.

### Macro Templates
Click **Templates** in the macro window to browse pre-made macros by category (M+ Dungeons, Raids, Leveling, etc.)

---

## 👥 For Boosters

> **You don't need the addon to be in the system.** Just link your character in Discord:
> ```
> /link-character name:YourName realm:YourRealm region:EU faction:Horde
> ```
> This is enough for roster invites, payout exports, and order tracking.

If you **do** install the addon, you get access to all features below.

---

## 📋 Order Tools

### Import Order Data
When a lead runs `/order-export WOW-0001` in Discord:
```
/ib order
```
Paste the string → **Group Inviter** opens with the buyer + boosters pre-filled, and **Buyer Whisperer** opens with a ready message.

### Import Boost Roster
When a lead runs `/roster-export WOW-0001,WOW-0002` in Discord:
```
/ib roster
```
Paste the string → **Group Inviter** opens with all booster names ready to invite.

### Import Payout List
When a lead runs `/payout-export WOW-0001,WOW-0002,WOW-0003` in Discord:
```
/ib payout
```
Paste the string → **Mail Sender** opens with each booster's name and gold amount pre-filled. Go to a mailbox and click Send.

---

## 🛠️ All Addon Features

### Group Inviter
```
/ib invite
```
Paste a list of names (one per line or comma-separated) → click **Parse & Invite** → invites sent automatically with delay.

### Buyer Whisperer
```
/ib whisper
```
Paste buyer names → set a template message → whispers sent automatically. Supports `name:custom message` format.

### Mail Sender
```
/ib mail
```
Paste `name:amount` lines → validates gold vs your balance → sends gold via mail. **Requires open mailbox.**

### Mail Log
```
/ib maillog
```
Searchable history of all sent/received mail with gold amounts.

### Trade Log
```
/ib tradelog
```
Searchable history of all trades — gold in, gold out, items exchanged.

### Gold Panel
```
/ib gold
```
Shows your current gold and gold across all your alts.

### Statistics Dashboard
```
/ib stats
```
30-day activity dashboard: macros sent, gold moved, trades completed, whispers, invites. Bar chart, daily breakdown table, CSV export.

### Import (Universal)
```
/ib import
```
Paste **any** encoded string from the bot — auto-detects the format and opens the right tool.

---

## 📊 Export to Discord

### Session Stats
```
/ib stats export
```
Generates a code → paste in Discord with `/report-session` → your activity gets logged.

### Trade Log
```
/ib tradelog export
```
Generates a code → paste in Discord with `/log-trades` → trades get logged for audit.

### Gold Balance
```
/ib gold export
```
Generates a code → paste in Discord with `/verify-gold` → confirms your gold balance.

---

## 🤖 Discord Bot Commands

### Everyone
| Command | What It Does |
|---------|-------------|
| `/link-character` | Link your WoW character (no addon needed) |
| `/verify-character <token>` | Verify from addon token |
| `/my-character` | Show your linked character & status |
| `/set-payment-alt name realm` | Set alt for gold payouts |
| `/report-session <string>` | Submit session stats |
| `/log-trades <string>` | Submit trade log |
| `/verify-gold <string>` | Verify gold balance |
| `/leaderboard` | Top advertisers ranking |

### Advertiser / Admin
| Command | What It Does |
|---------|-------------|
| `/macro-export` | Generate macro import string with prices |
| `/announce-prices` | Post price macros in a channel |
| `/order-export <orders>` | Export order data for addon |
| `/roster-export <orders>` | Export booster roster for addon |
| `/payout-export <orders>` | Export gold payout list for addon |
| `/whisper-export <orders>` | Export whisper templates for addon |

> 💡 **Bulk support:** Use commas for multiple orders: `/payout-export WOW-0001,WOW-0002,WOW-0003`

### Admin Only
| Command | What It Does |
|---------|-------------|
| `/admin-link @user name realm` | Override a user's linked character |

---

## ⚙️ Settings
```
/ib settings
```
- **General:** Minimap icon toggle
- **Macro Settings:** Default cooldown, channel, rotation mode
- **BNet Sync:** Password, interval, friend tag
- **Log Settings:** Mail/trade log retention (max entries)
- **Discord Integration:** Verification status, linked character, re-verify button

---

## ❓ Troubleshooting

**"You must verify your character first"**
→ Type `/ib verify` and follow the verification steps above.

**"Invalid unlock code format"**
→ Copy the full code from Discord including `IBOK-` prefix. Casing doesn't matter.

**"Too many failed attempts"**
→ Wait 60 seconds and try again. Make sure you're using the correct unlock code.

**"You already have X linked"**
→ Each user can only have one character. Ask an admin to run `/admin-link` to change it.

**"These boosters have no linked character"**
→ The booster needs to run `/link-character` in Discord first.

**Addon features stopped working after name change**
→ Ask an admin to run `/admin-link @you NewName NewRealm`, then `/ib verify` again in-game.

---

*InfinityBoost Tools v1.0.0 — Built for the InfinityBoost team* 🚀
