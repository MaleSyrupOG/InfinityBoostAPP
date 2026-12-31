# InfinityBoost Tools — Setup Guide

This guide walks you through setting up the addon and linking your WoW character to Discord.

---

## Step 1: Install the Addon

1. Copy the `InfinityBoostTools` folder into your WoW AddOns directory:
   ```
   World of Warcraft/_retail_/Interface/AddOns/InfinityBoostTools/
   ```
2. Restart WoW or type `/reload` in chat.
3. You should see **IB v1.6.0 loaded** in chat and a minimap button.

> All features are **locked** until you complete verification (Step 2-4).
> Only `/ib verify`, `/ib unlock`, `/ib version`, and `/ib help` work before that.

---

## Step 2: Generate Your Verification Token (In WoW)

1. Log into the character you use for boosting/advertising.
2. Type `/ib verify` in chat.
3. The window **Character Verification** opens with a text to copy, like:
   ```
   /verify-character IBV-YourName-YourRealm-EU-Horde-3fa9c02b71
   ```
4. Press **Ctrl+A** then **Ctrl+C** to copy the text.

> The token auto-detects your character name, realm, region, and faction.
> If you run `/ib verify` again, it shows the same token (doesn't regenerate).

---

## Step 3: Verify in Discord

1. Go to your InfinityBoost Discord server.
2. In any channel, type the command you copied:
   ```
   /verify-character IBV-YourName-YourRealm-EU-Horde-3fa9c02b71
   ```
3. The bot responds with a confirmation and an **unlock code**:
   ```
   Character Verified!
   Character: YourName-YourRealm (EU/Horde)

   Unlock Your Addon
   Type this in WoW:
   /ib unlock IBOK-3fa9c02b71-1798600000
   ```
4. Copy the `/ib unlock ...` line.

---

## Step 4: Unlock the Addon (In WoW)

1. Go back to WoW.
2. Type the unlock command you got from Discord:
   ```
   /ib unlock IBOK-3fa9c02b71-1798600000
   ```
3. You'll see: **Addon unlocked for YourName-YourRealm. All features enabled!**

> The unlock is **permanent** — it persists across sessions and game restarts. It is of that character.
> **On a new computer**, or after **Reset & Re-verify** in Settings, do steps 2 to 4 again with the same character: Discord gives you the code again, and nothing else changes.
> **For another character**, or after a name change: Discord keeps one character for each person, and an admin changes it with `/admin-link`. The bot sends you the code of the new one in a private message, for step 4. The ones that you unlocked before stay unlocked.
> `/ib gold-list` and `/ib arrived` work on every character of an account where one was unlocked: the gold can be with another one.

---

## Step 5: Set Your Payout Character (Optional)

If you want gold payouts sent to a **different character** than your main:

1. In Discord, type:
   ```
   /set-payout-alt name:BankAlt realm:YourRealm
   ```
2. The bot confirms:
   ```
   Payout Character Set
   Main Character: YourName-YourRealm
   Payouts Go To: BankAlt-YourRealm
   ```

Now when an admin runs `/payout-export`, your gold goes to `BankAlt-YourRealm` instead of your main.

**To clear it** (payouts go back to main):
```
/set-payout-alt
```
Leave both fields empty.

**To check your current setup:**
```
/my-character
```
Shows your main character, verification status, and payout character.

---

## Sending Gold by Mail

For advertisers who hand over the gold of their customers, and for admins who send payouts. Everything works without the addon too, with the buttons of the website and of Discord.

1. **Copy the list.** Advertisers: **Copy for the Addon** in the page of the order or in My Orders, or the button under `/hand-over` in Discord. Admins: the same button in Booster Payouts and Advertiser Payouts, or `/payout-export` in Discord.
2. **In WoW**, open a mailbox, type `/ib gold-list`, paste the list and press **Load**. Press **Send**: it says how many mails, how much gold and to how many characters, and asks once. Each order or payout is one mail.
3. **Copy the code that it gives back** and paste it where you copied the list, in **Paste the Code of the Addon**, or in Discord with `/gold-sent`. It marks them all at once.

Good to know:
- A mail with gold from another account takes about an hour to arrive.
- The game asks before it sends gold to somebody who is not in your guild, your friends list or your account. Only you can press its button: the addon waits.
- If the row says **Not sure**, nobody knows if that mail was sent. Look at your gold, and press **Sent It** or **Did Not**. The addon never sends it again by itself.
- You can paste the same list again, also with another character of the account: what was sent is not sent again. If you copy the code later, it is still there: **Older List** has the ones of before.
- The game saves this when you leave or type `/reload`. If the game crashes in the middle, look at your gold before you send the rest.
- If a mail comes back to you, send it by hand: for the addon it was sent.
- Gold can only go to characters of your realm, or of one that is connected to it. For the rest, trade it.

**What arrived (admins).** The addon keeps the mails with gold and the code of an order (`PAY-...`) as their subject from when you open the mailbox, also if you take the gold first. Type `/ib arrived`, press **Copy the New Ones**, and paste the code in **Paste What Arrived in Your Mail** (Advertiser Payouts or Transactions, on the website) or in Discord with `/admin arrived`. You read what each mail would do, and nothing is written down until you say yes.

---

## For Boosters Who Don't Use the Addon

If you only boost (don't advertise), you **don't need the addon**. Just link your character in Discord:

```
/link-character name:YourName realm:YourRealm region:EU faction:Horde
```

This lets the system know your character name for:
- Roster invites (`/roster-export`)
- Gold payouts (`/payout-export`)
- Order assignments (`/order-export`)

You can still set a payout character with `/set-payout-alt`.

---

## Quick Reference

### WoW Commands

| Command | What It Does |
|---------|-------------|
| `/ib help` | List the commands in the chat |
| `/ib verify` | Generate verification token (copyable dialog) |
| `/ib unlock <code>` | Unlock addon with Discord verification code |
| `/ib macro` | Open Macros |
| `/ib macrostats` | Open Macro Performance |
| `/ib invite` | Open Group Inviter |
| `/ib whisper` | Open Buyer Whisperer |
| `/ib buyeralert` | Turn on or off Buyer Alert, the sound of a whisper that may be of a buyer |
| `/ib gold-list` | Open Gold List: send the gold of a list by mail, and get the code that says it |
| `/ib arrived` | Open What Arrived: the mails with gold and the code of an order, to copy them |
| `/ib mail` | Open Mail Sender, for mails that you write yourself |
| `/ib maillog` | Open Mail Log |
| `/ib tradelog` | Open Trade Log |
| `/ib gold` | Open Gold Panel |
| `/ib goldchart` | Open Gold Chart |
| `/ib profit` | Open Profit Tracker |
| `/ib payoutcalc` | Open Payout Calculator |
| `/ib orders` | Open Live Orders, with what the companion app brings |
| `/ib queue` | Open Order Queue |
| `/ib stats` | Open Statistics |
| `/ib quickimport` | Open Quick Import, a small box to paste any encoded string, as `/ib import` |
| `/ib import` | Import any encoded string (auto-detects format) |
| `/ib pricelist` | Import price list from Discord |
| `/ib order` | Import order data |
| `/ib payout` | Import a payout list of before (`[IBPayout:1]`) |
| `/ib roster` | Import boost roster |
| `/ib stats export` | Export session stats to Discord |
| `/ib tradelog export` | Export trade log to Discord |
| `/ib settings` | Open Settings |
| `/ib version` | Show addon version |

### Discord Commands

| Command | Who | What It Does |
|---------|-----|-------------|
| `/link-character` | Everyone | Quick-link your WoW character (no addon needed) |
| `/verify-character <token>` | Everyone | Verify character from addon token, and get its unlock code. The same character can do it again |
| `/my-character` | Everyone | Show linked character and status |
| `/set-payout-alt name realm` | Everyone | Set alt character for gold payouts |
| `/admin-link @user name realm region faction` | Admins | Override a user's linked character. They get its unlock code in a private message |
| `/macro-export` | Advertisers and admins | Generate macro templates with live prices |
| `/announce-prices` | Admins | Post price macros in a channel |
| `/order-export <orders>` | Boosters, advertisers and admins | Export order data for Group Inviter and Buyer Whisperer. Of a raid run (`RUN-12`), everybody who goes in it |
| `/roster-export <orders>` | Boosters, advertisers and admins | Export booster roster for Group Inviter. Of a raid run (`RUN-12`), who boosts in it and its customers |
| `/payout-export <orders>` | Admins | Open the payouts of some orders, or of a raid run (`RUN-12`), and get their list for `/ib gold-list` |
| `/hand-over [order]` | Everyone | What an advertiser hands over, with a button that gives its list for `/ib gold-list` |
| `/gold-sent <code>` | Everyone | Paste the code that `/ib gold-list` gives once the mails were sent |
| `/whisper-export <orders>` | Boosters, advertisers and admins | Export whisper templates for Buyer Whisperer. Of a raid run (`RUN-12`), for each of its customers |
| `/report-session <string>` | Boosters, advertisers and admins | Submit addon session stats to the staff |
| `/log-trades <string>` | Boosters, advertisers and admins | Submit addon trade log to the staff |

> **The two reports to the staff** have to be of the character that you linked. `/ib stats export` counts as gold sent what you give in trades and what the Mail Sender sends. `/ib tradelog export` has the gold in copper, as the game counts it (1 gold is 10,000 copper): the bot divides it, and the staff reads it in gold.

> **Multi-order support:** `/order-export`, `/roster-export`, `/payout-export`, and `/whisper-export` accept comma-separated order numbers:
> ```
> /payout-export WOW-0001,WOW-0002,WOW-0003
> ```
> All of them accept raid runs too: `/order-export RUN-12`. For more than 5 people, the addon turns the party into a raid as soon as somebody accepts, and then invites the others. Several customers at once, each with their own message, need version 1.3.0 of the addon: an older one reads only the first.

---

## Troubleshooting

**"You must verify your character first"**
You haven't completed the verification flow. Start with `/ib verify`.

**"Invalid unlock code format"**
Make sure you're copying the full code including `IBOK-` prefix. The addon lowercases everything so casing doesn't matter.

**"Unlock code does not match"**
Each character has its own code, and this one is of another. Log into the character that you want to unlock, type `/ib verify` and follow the steps. If an admin linked you by hand, a letter of the name or of the realm can be wrong: `/my-character` shows them.

**"Other faction" in Group Inviter**
The game may not let you invite somebody who does not play your faction, so the addon does not do it by itself and goes on with the others. Put your group in the Group Finder and they apply to it, or become BattleTag friends and invite them with `/invite`. The addon marks them as joined when they come. It knows the faction from `/order-export` and `/roster-export` since version 1.6.0, of who has said it: a name that you write is invited.

**The code of `/admin-link` does not work**
The addon takes it since version 1.5.0. Install the new one, or do steps 2 to 4 with that character.

**"You already have X linked"**
Each user can only have one linked character. Ask an admin to run `/admin-link @you NewChar NewRealm region faction`.

**"You already have X verified"**
You pasted the token of another character, and Discord keeps one for each person. Ask an admin to run `/admin-link @you NewChar NewRealm region faction`: your invites and payouts go to the new one, and you get its unlock code in a private message.

**"Cannot export roster. Unlinked boosters: ..."**, or **"without a character"** in a payout
Those boosters haven't linked their character. They need to run `/link-character` first.

**"Unknown import type: [IBGold]"**
Your addon is older than the list. Install version 1.1.0 or a newer one: nothing was sent.

**The addon is locked after a name change, or on another character**
It is unlocked for each character. Ask an admin to run `/admin-link @you NewChar NewRealm region faction` with the new name, or with the other character: the invites and the payouts go to it, and you get its unlock code in a private message. Meanwhile `/ib gold-list` and `/ib arrived` still work.
