# InfinityBoost Tools — Setup Guide

This guide walks you through setting up the addon and linking your WoW character to Discord.

---

## Step 1: Install the Addon

1. Copy the `InfinityBoostTools` folder into your WoW AddOns directory:
   ```
   World of Warcraft/_retail_/Interface/AddOns/InfinityBoostTools/
   ```
2. Restart WoW or type `/reload` in chat.
3. You should see **IB v1.0.0 loaded** in chat and a minimap button.

> All features are **locked** until you complete verification (Step 2-4).
> Only `/ib verify`, `/ib unlock`, `/ib version`, and `/ib help` work before that.

---

## Step 2: Generate Your Verification Token (In WoW)

1. Log into the character you use for boosting/advertising.
2. Type `/ib verify` in chat.
3. A dialog window opens with a copyable text like:
   ```
   /verify-character IBV-YourName-YourRealm-EU-Horde-a3f9x2
   ```
4. Press **Ctrl+A** then **Ctrl+C** to copy the text.

> The token auto-detects your character name, realm, region, and faction.
> If you run `/ib verify` again, it shows the same token (doesn't regenerate).

---

## Step 3: Verify in Discord

1. Go to your InfinityBoost Discord server.
2. In any channel, type the command you copied:
   ```
   /verify-character IBV-YourName-YourRealm-EU-Horde-a3f9x2
   ```
3. The bot responds with a confirmation and an **unlock code**:
   ```
   Character Verified!
   Character: YourName-YourRealm (EU/Horde)

   Unlock Your Addon
   Type this in WoW:
   /ib unlock IBOK-xxxxxx-xxxxxxxxxx
   ```
4. Copy the `/ib unlock ...` line.

---

## Step 4: Unlock the Addon (In WoW)

1. Go back to WoW.
2. Type the unlock command you got from Discord:
   ```
   /ib unlock IBOK-xxxxxx-xxxxxxxxxx
   ```
3. You'll see: **Addon unlocked for YourName-YourRealm. All features enabled!**

> The unlock is **permanent** — it persists across sessions and game restarts.
> You never need to verify again unless you reset it from Settings.

---

## Step 5: Set Your Payout Character (Optional)

If you want gold payouts sent to a **different character** than your main:

1. In Discord, type:
   ```
   /set-payment-alt name:BankAlt realm:YourRealm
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
/set-payment-alt
```
Leave both fields empty.

**To check your current setup:**
```
/my-character
```
Shows your main character, verification status, and payout character.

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

You can still set a payout character with `/set-payment-alt`.

---

## Quick Reference

### WoW Commands

| Command | What It Does |
|---------|-------------|
| `/ib verify` | Generate verification token (copyable dialog) |
| `/ib unlock <code>` | Unlock addon with Discord verification code |
| `/ib macro` | Open Macro Manager |
| `/ib invite` | Open Group Inviter |
| `/ib whisper` | Open Buyer Whisperer |
| `/ib mail` | Open Mail Sender |
| `/ib maillog` | Open Mail Log |
| `/ib tradelog` | Open Trade Log |
| `/ib gold` | Open Gold Panel |
| `/ib import` | Import any encoded string (auto-detects format) |
| `/ib pricelist` | Import price list from Discord |
| `/ib order` | Import order data |
| `/ib payout` | Import payout list |
| `/ib roster` | Import boost roster |
| `/ib stats export` | Export session stats to Discord |
| `/ib tradelog export` | Export trade log to Discord |
| `/ib settings` | Open Settings panel |
| `/ib version` | Show addon version |

### Discord Commands

| Command | Who | What It Does |
|---------|-----|-------------|
| `/link-character` | Everyone | Quick-link your WoW character (no addon needed) |
| `/verify-character <token>` | Everyone | Verify character from addon token |
| `/my-character` | Everyone | Show linked character and status |
| `/set-payment-alt name realm` | Everyone | Set alt character for gold payouts |
| `/admin-link @user name realm` | Admins | Override a user's linked character |
| `/macro-export` | Advertisers and admins | Generate macro templates with live prices |
| `/announce-prices` | Admins | Post price macros in a channel |
| `/order-export <orders>` | Boosters, advertisers and admins | Export order data for Group Inviter |
| `/roster-export <orders>` | Boosters, advertisers and admins | Export booster roster for Group Inviter |
| `/payout-export <orders>` | Admins | Export gold payout list for Mail Sender |
| `/whisper-export <orders>` | Boosters, advertisers and admins | Export whisper templates for Buyer Whisperer |
| `/report-session <string>` | Boosters, advertisers and admins | Submit addon session stats to the staff |
| `/log-trades <string>` | Boosters, advertisers and admins | Submit addon trade log to the staff |

> **The two reports to the staff** have to be of the character that you linked. `/ib stats export` counts as gold sent what you give in trades and what the Mail Sender sends. `/ib tradelog export` has the gold in copper, as the game counts it (1 gold is 10,000 copper): the bot divides it, and the staff reads it in gold.

> **Multi-order support:** `/order-export`, `/roster-export`, `/payout-export`, and `/whisper-export` accept comma-separated order numbers:
> ```
> /payout-export WOW-0001,WOW-0002,WOW-0003
> ```

---

## Troubleshooting

**"You must verify your character first"**
You haven't completed the verification flow. Start with `/ib verify`.

**"Invalid unlock code format"**
Make sure you're copying the full code including `IBOK-` prefix. The addon lowercases everything so casing doesn't matter.

**"You already have X linked. Contact an admin to change it."**
Each user can only have one linked character. Ask an admin to run `/admin-link @you NewChar NewRealm`.

**"These boosters have no linked character"**
Some boosters on the order haven't run `/link-character`. They need to do that before roster/payout exports work.

**Addon features stopped working after name change**
Run `/ib verify` again to generate a new token, then re-verify in Discord.
