# 1 — Installation & Setup

📘 **InfinityBoost Tools — Addon Guide**

**📥 Installation**
1. Download `InfinityBoostTools-v1.3.1.zip`
2. Extract `InfinityBoostTools` folder to: `World of Warcraft/_retail_/Interface/AddOns/`
3. Restart WoW or `/reload`

⚠️ **The addon is locked until you verify your character.**

**🔐 Verification (3 steps)**

**Step 1** — In WoW, type: `/ib verify`
A dialog opens with a copyable command. Ctrl+A → Ctrl+C.

**Step 2** — In Discord, paste:
`/verify-character IBV-YourName-YourRealm-EU-Horde-xxxxxxxxxx`
Bot gives you an unlock code.

**Step 3** — In WoW, type: `/ib unlock IBOK-xxxxxxxxxx-1234567890`
✅ Addon unlocked permanently!

**💰 Payout Character (Optional)**
Set a different character for gold payouts:
`/set-payment-alt name:BankAlt realm:YourRealm`
Clear it: `/set-payment-alt` (empty)
Check setup: `/my-character`

**👥 Boosters Without Addon**
You don't need the addon. Just link in Discord:
`/link-character name:YourName realm:YourRealm region:EU faction:Horde`
This is enough for roster invites and payout exports.

---
# 2 — Advertiser Features

🎯 **For Advertisers**

**Macro Manager** — `/ib macro`
Create and send advertising macros with dynamic variables:
- `..pname..` → your character name
- `..realm..` → your realm
- `..ach..` → achievement links
- Multi-channel (Trade + Services at once)
- Cooldown timer, rotation (sequential/random)
- BNet sync to share with team

**Import Prices from Discord**
Run `/macro-export` in Discord → you get a string.
Type `/ib pricelist` → paste → Import → macros updated with current prices.

**Templates**
Click **Templates** in macro window → browse by category (M+, Raids, Leveling, etc.) → select → edit → save.

**Statistics** — `/ib stats`
30-day dashboard: macros sent, gold moved, trades, whispers, invites. Bar chart + daily table + CSV export.

---
# 3 — Order & Payout Tools

📋 **Order Tools**

All these work by: a lead/admin runs a Discord command → you get a string → paste in WoW.

**Order Import** — `/ib order`
From: `/order-export WOW-0001`, or `/order-export RUN-12` for a raid run
Opens Group Inviter with buyers + boosters, and Buyer Whisperer with a ready message for each buyer.

**Roster Import** — `/ib roster`
From: `/roster-export WOW-0001,WOW-0002`, or `/roster-export RUN-12` for a raid run
Opens Group Inviter with all booster names ready to invite. For a run it has its customers too. With more than 5 people the addon turns the party into a raid as soon as somebody accepts, and then invites the others.

**Whisper Import** — `/ib import`
From: `/whisper-export WOW-0001`, or `/whisper-export RUN-12` for a raid run
Opens Buyer Whisperer with the name and the message of each buyer pre-filled.

**Universal Import** — `/ib import`
Paste any encoded string → addon auto-detects format and opens the right tool.

💡 **Bulk support:** comma-separate orders: `/roster-export WOW-0001,WOW-0002`

💰 **Gold by Mail** — `/ib gold-list`
Admins: `/payout-export WOW-0001,WOW-0002,WOW-0003`, `/payout-export RUN-12` for everybody who finished a raid run, or **Copy for the Addon** in Booster Payouts and Advertiser Payouts.
Advertisers: the button under `/hand-over`, or **Copy for the Addon** in My Orders.
Open a mailbox → paste → Load → Send. One mail for each order or payout, and it asks once.
Then paste the code that it gives with `/gold-sent`, or on the website: it marks them all at once.
⚠️ **Not sure** next to a mail? Look at your gold and say **Sent It** or **Did Not**. It never sends it again by itself.
⏳ A mail with gold can take an hour to arrive.

📬 **What Arrived (Admin Only)** — `/ib arrived`
Open your mailbox, press **Copy the New Ones** and paste the code with `/admin arrived` or on the website. You say yes to each one before anything is written down.

---
# 4 — All Commands & Tools

🛠️ **Addon Commands**
```
/ib macro      - Macro Manager
/ib invite     - Group Inviter
/ib whisper    - Buyer Whisperer
/ib gold-list  - Send the gold of a list (needs mailbox)
/ib arrived    - What arrived with the code of an order
/ib mail       - Mail Sender (needs mailbox)
/ib maillog    - Mail Log
/ib tradelog   - Trade Log
/ib gold       - Gold Panel
/ib stats      - Statistics Dashboard
/ib import     - Import any string
/ib pricelist  - Import price list
/ib order      - Import order data
/ib payout     - Import a payout list of before
/ib roster     - Import roster
/ib settings   - Settings
/ib verify     - Generate verify token
/ib unlock     - Unlock addon
```

**Export to Discord:**
```
/ib stats export     → paste with /report-session
/ib tradelog export  → paste with /log-trades
```
Those two go to the staff. They are for boosters, advertisers and admins, and have to be of the character that you linked.
The stats count as gold sent what you give in trades and what the Mail Sender sends. The trade log has the gold in copper, as the game counts it: the bot shows it in gold.

---
# 5 — Discord Bot Commands & Troubleshooting

🤖 **Discord Bot Commands**

**Everyone:** `/link-character` `/verify-character` `/my-character` `/set-payment-alt` `/hand-over` `/gold-sent`

**Boosters, advertisers and admins:** `/order-export` `/roster-export` `/whisper-export` `/report-session` `/log-trades`

**Advertisers and admins:** `/macro-export`

**Admins:** `/admin-link @user name realm` `/announce-prices` `/payout-export`

❓ **Troubleshooting**

**"You must verify your character first"** → `/ib verify` and follow steps.
**"Invalid unlock code format"** → Copy full code including `IBOK-` prefix.
**"Too many failed attempts"** → Wait 60 seconds.
**"You already have X linked"** → Ask admin: `/admin-link @you NewName NewRealm`
**"Boosters have no linked character"** → They need `/link-character` in Discord.
**Only the first customer was invited or got a message** → Your addon is older than 1.3.0. Install the new one.
**Features broke after name change** → Admin runs `/admin-link`, then `/ib verify` again.

*InfinityBoost Tools v1.3.1* 🚀
