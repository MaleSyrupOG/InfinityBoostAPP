# Discord Bot Commands — By Role

All commands are Discord slash commands. Type `/` in any server channel to see available commands.

---

## Customer Commands

| Command | Description | Details |
|---------|-------------|---------|
| `/order` | Create a new boost order | Opens order flow with service selection. A menu takes 25 services: with more, it says which ones it shows and two buttons, Previous and Next, reach the rest. The menu shows what this customer pays: the discount of their loyalty tier is already in its prices, and it says which one. The answer lists the price, the discount and what is left to pay, which is what the payment ticket asks for. Whoever has affiliate or milestone balance, the same one as on the web, gets one more step after the form: a private message with how much there is, where they choose each balance on its own, read the price, the discount, the balance used and what is left to pay, and confirm. Nothing is ordered or taken before that. If the balance covers everything, the order is confirmed on its own and has no payment ticket. If the balance changed meanwhile, the order is refused and the message shows the new figures. Cancelling the order gives the balance back. A suspended account cannot order, here or with any other command. A service on sale shows the old price, the new one and until when. If the price changes before the order is sent, nothing is bought and a new menu shows the new price. A service with options to choose links to its page on the web. A service done by a team says how many boosters it has, and that the price is for all of them |
| `/my-status` | Check status of your active order | Shows current order progress |
| `/my-orders` | View your order history | Lists past and current orders |
| `/profile` | View your customer profile and loyalty status | Shows tier, lifetime spend, milestones |
| `/referral` | Get your referral code to share | Generates a shareable referral link |
| `/apply-referral` | Apply a referral code from a friend | One-time use, links you to referrer |
| `/schedule` | Schedule a boost for a specific time | Set a preferred date/time (UTC) for your order, up to 60 days ahead (`SCHEDULE_MAX_DAYS` in the backend). Same menu, prices, loyalty discount, balance, teams and rules as `/order` |
| `/services` | Browse available boosting services | View all services with the price of now: a sale crosses out the old price and says until when. The prices are the ones for everybody: a note says that the discount of a loyalty tier comes off when ordering. A service or a bundle done by a team says how many boosters it has. If there are more bundles than fit in the message, it says how many are left on the web |
| `/link-character` | Quick-link your WoW character (unverified) | Basic character association |
| `/verify-character` | Verify your WoW character with addon token | Full verification via in-game addon |
| `/my-character` | Show your linked character and verification status | Displays current link info |
| `/set-payment-alt` | Set a different character for gold payouts | For receiving gold on an alt |
| `/ticket` | Create a support ticket | Opens a private support channel. If the staff has answered and nobody writes for 48 hours (`TICKET_INACTIVE_HOURS`), it closes by itself with its transcript, and whoever asked is mentioned 24 hours before. While they wait for an answer it stays open, and the admins are called after 24 hours. The ticket of an order or of a dispute never closes for being quiet: it ends when the order is cancelled, when it is completed and everybody in it is paid (at once if there is nothing to pay), or when the dispute is resolved |
| `/apply-booster` | Apply to become a booster | Submit a booster application. The staff gets it in their channel with Approve and Reject, like the ones sent from the web. Those buttons need the permission to manage recruitment of the account on the web, as the panel does. The result is a private message, with the notes of the staff if it is a no |
| `/apply-advertiser` | Apply to become an advertiser | Submit an advertiser application. It says what each tier earns now. The staff gets it in their channel with Approve and Reject, like the ones sent from the web. Those buttons need the permission to manage recruitment of the account on the web, as the panel does. The result is a private message, with the notes of the staff if it is a no |

---

## Booster Commands

All customer commands above are also available to boosters.

| Command | Description | Details |
|---------|-------------|---------|
| `/booster progress` | Post an update of an order in progress | A text, a percentage and a picture if you want (JPG, PNG, GIF or WebP, up to 10 MB, 20 for each order). The picture is a screenshot of the order like the ones uploaded on the web: everybody of the order sees it there and in the ticket. If it is refused, nothing is posted and the answer says why |
| `/my-earnings` | View pending and confirmed payments | Shows gold owed and payment history. If it could not be read, it says so: it is not that there is none |
| `/confirm-payout` | Confirm you received a payout | Marks a pending payout as received. The button of the message does the same. Once it is saved, neither of them says that there was an error because Discord refused a message, and doing it again says that it is confirmed and pays nothing twice. If the payout is refused, the answer says why |
| `/invite` | Invite boosters to the team of an order | For the team leader and the admins, only in the order ticket. `/invite @user1 tank @user2 healer`; without a role, the first one that is free. The invitation is a private message with Accept and Decline, and the answer to the command says how each one ended: private messages closed, not in the server, or busy in another order. Without names, it lists the boosters who are not in the team |
| `/remove` | Take a booster out of the team, or withdraw their invitation | For the team leader and the admins, only in the order ticket. They lose the ticket, or the buttons of the invitation. Once the order has started, only an admin can: whoever is out is not paid, and the order goes back to building its team until somebody takes their place |
| `/start` | Start the boost once every place of the team is accepted | Only for the team leader, in the order ticket |
| `/leave` | Leave the team of an order before it starts | For a member of the team, in the order ticket. The leader cannot leave |
| `/report-session` | Submit addon session stats | Paste `[IBStats:1]` data from addon |
| `/log-trades` | Submit addon trade log | Paste `[IBTrades:1]` data from addon |
| `/verify-gold` | Verify your gold balance | Paste `[IBGold:1]` data from addon |
| `/order-export` | Export order data for addon | Generates Group Inviter + Whisper import strings. If it does not fit in the message, it comes in a file |
| `/roster-export` | Export booster roster for addon | Generates Group Inviter roster import string. If it does not fit in the message, it comes in a file |
| `/whisper-export` | Export whisper templates for addon | Generates Buyer Whisperer import string. If it does not fit in the message, it comes in a file |
| `/close-ticket` | Close a support ticket | Staff action to resolve a ticket channel |

---

## Advertiser Commands

All customer commands above are also available to advertisers.

| Command | Description | Details |
|---------|-------------|---------|
| `/book-order` | Book an order for a customer | Create orders on behalf of customers. The answer says your cut and the rate that the order keeps. It is refused if the account of the customer, or your own, is suspended |
| `/my-ad-orders` | View orders you've booked | Lists your advertiser order history, with your cut of each order and its rate |
| `/ad-earnings` | View your advertiser earnings | Shows your earnings, your rate and tier, and what leads to the next one. The rates are the ones of Rates & Rewards in the panel |
| `/macro-export` | Generate addon import string with service prices | For in-game macro price lists. Uses the sale prices, without the loyalty discount of anybody, and says when those sales end: the macros keep the price after that. Each macro names only the regions where its service is sold, and a service that is sold in none is left out. If the string does not fit in the message, it comes in a file |
| `/order-export` | Export order data for addon | Generates Group Inviter + Whisper import strings. If it does not fit in the message, it comes in a file |
| `/roster-export` | Export booster roster for addon | Generates Group Inviter roster import string. If it does not fit in the message, it comes in a file |
| `/whisper-export` | Export whisper templates for addon | Generates Buyer Whisperer import string. If it does not fit in the message, it comes in a file |

---

## Admin Commands

All commands from every role above are available to admins, plus:

| Command | Description | Details |
|---------|-------------|---------|
| `/admin-link` | Override a user's linked character | Force-set character for any user |
| `/applications` | View pending booster applications | Review and approve/deny applications |
| `/announce-prices` | Post macro export in a channel | Publishes current price list publicly, with the same macros as `/macro-export`. Tells only you when its sales end |
| `/leader` | Choose another leader for the team of an order | Only in the order ticket, before or after the start. `/leader @user healer`. Somebody of the team keeps their role; anybody else takes the role of the old leader if you do not say one. The old leader is out and is not paid, the ticket changes hands and everybody is told. The new leader starts the order when the team is complete |
| `/payout-export` | Export gold payout list for addon Mail Sender | Multi-order payout export for mass mail. It needs the permission to manage payments of your account on the web, as Booster Pays does: the role of Discord is not enough. It sends what Booster Pays owes with the shares that were saved, and says which orders or boosters it leaves out and why: not completed, already paid, or with a payout on its way. It reserves nothing: open the payouts in Booster Pays after sending them |
| `/report` | Generate a performance report | Server-wide analytics and stats |
| `/close-ticket` | Close a support ticket | Resolve a ticket channel |
