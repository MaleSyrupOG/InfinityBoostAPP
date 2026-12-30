# Discord Bot Commands — By Role

All commands are Discord slash commands. Type `/` in any server channel to see available commands. `bot/tests/test_commands_doc.py`
fails if one is missing here or in `/help`.

The statuses, the stages and the teams have the names, the colours and the icons of the website (`bot/looks.py`), and every date is
shown in the local time of whoever reads it.

## Who sees each command

Discord shows every command to everybody in the server, except `/applications`, `/report` and the ones of `/admin`: those are only
shown to whoever has the Administrator permission. A command that is not hidden looks at who uses it. Whoever cannot use it reads
which role they need, nobody else sees that answer, and nothing is done.

| Who can use it | Commands |
|----------------|----------|
| Everybody | The customer commands, `/confirm-payout` for a payout of their own, `/hand-over` for the gold of an order that they booked, and `/gold-sent` for the gold that they sent with the addon |
| Whoever is in the team of the ticket, and the admins | `/invite`, `/remove`, `/start`, `/leave`, each one with the rule that is below |
| Boosters and admins | The ones of `/booster`, `/my-payouts`, `/close-ticket` |
| Advertisers and admins | `/book-order`, `/my-ad-orders`, `/ad-earnings`, `/macro-export` |
| Boosters, advertisers and admins, with a linked character | `/order-export`, `/roster-export`, `/whisper-export`, `/report-session`, `/log-trades` |
| Admins | The rest: `/admin`, `/applications`, `/report`, `/admin-link`, `/announce-prices`, `/leader`, `/payout-export` |

The roles are the ones of `BOOSTER_ROLE_ID`, `ADVERTISER_ROLE_ID` and `ADMIN_ROLE_ID`: one that is not set is a role that nobody has.
`/help` lists only what each one can use. The owner of the server can hide a command, or show it to some roles only, in Server
Settings, Integrations. The bot lets the owner of the website (`OWNER_DISCORD_ID`) use all of them without any role, but Discord
does not know who that is: without the Administrator permission, the hidden ones have to be shown to them there. The same goes for the channels of the tickets:
they open to the role of `ADMIN_ROLE_ID`, which is the one that they mention, and to the administrators of the server.
`bot/tests/test_who_can_use.py` goes through all of the commands.

---

## Customer Commands

| Command | Description | Details |
|---------|-------------|---------|
| `/order` | Create a new boost order | Opens order flow with service selection. A menu takes 25 games or services: with more, it says which ones it shows and two buttons, Previous and Next, reach the rest. The menu shows what this customer pays: the discount of their loyalty tier is already in its prices, and it says which one. The answer lists the price, the discount and what is left to pay, which is what the payment ticket asks for. Whoever has affiliate or milestone balance, the same one as on the web, gets one more step after the form: a private message with how much there is, where they choose each balance on its own, read the price, the discount, the balance used and what is left to pay, and confirm. Nothing is ordered or taken before that. The payment ticket says how to pay, in the steps of the web: which character gets the gold and the code to whisper. Its button **I Sent the Gold** does the same as Mark Payment Submitted on the page of the order: only whoever ordered can use it, it asks once if they are sure, and then the admins are called and no deadline cancels the order. Whoever pays in parts presses it for each one. It works after a restart of the bot, and an open ticket that does not have it gets it by itself in a minute. It is there only while there is gold to send and a character that receives it. A screenshot helps, and is optional. If the advertiser who booked the order collects its gold, the ticket names their character and says that they hand it to an admin, and nobody calls the admins until there is something for them to look for. If an admin collects it instead since then, the ticket says whom to pay now, and its button **I Had Already Paid** is for whoever had paid the advertiser and had not said it. If the ticket cannot be opened, because its category is full for example (Discord takes 50 channels in each one), the answer says so and links to the page of the order, and the admins are told. If no character receives the gold of that region and faction yet, it says to wait there for an admin, and it shows no date: the time to pay starts when there is one, and the ticket says then who it is and until when. If an admin sends the order back to wait for its payment, its payment ticket says it, or a new one if that was closed. If the balance covers everything, the order is confirmed on its own and has no payment ticket. If the balance changed meanwhile, the order is refused and the message shows the new figures. Cancelling the order gives the balance back. A suspended account cannot order, here or with any other command. A service on sale shows the old price, the new one and until when. If the price changes before the order is sent, nothing is bought and a new menu shows the new price. The form asks for the region and the faction in one list. A service with options to choose links to its page on the web. A raid says "From" and what its cheapest seat costs, and leads to its runs: nobody orders one here. A custom order waits for a price of the staff, and a customer can have three of them waiting at once, here and on the web together, whoever asked for them. A service done by a team says how many boosters it has, and that the price is for all of them |
| `/my-status` | Check status of your active order | The status or the stage of the order, with the words of its page, its price, when it was made and the time that was asked for. The date to pay before is in its payment ticket and on its page. If its advertiser has the gold, it says that it was paid and starts when an admin has it, or, if it was cancelled, who gives it back. The names of who does it, or that nobody is assigned yet: nothing of that once it is cancelled. For a team, also how many boosters it has and whether its leader is still recruiting |
| `/my-orders` | View your order history | Lists past and current orders |
| `/profile` | View your customer profile and loyalty status | The loyalty tier, its discount and how many completed orders are left for the next one, as on the dashboard of the web, with the orders and the gold spent |
| `/referral` | Get your referral code and link to share | Shows the code, a link and what they give, in the words of the web: a part of the first completed order that the friend makes themselves, for each of the two, up to a limit. An order that an advertiser books for them pays the advertiser for the customer: it gives no reward and does not use the code up. It counts the gold paid, after discounts and without the balance used, goes to the milestone balance when that order is completed and is not taken back. The numbers are the ones of Rates & Rewards in the panel. Whoever opens the link and signs in has no code to write, and the dashboard of the web copies the same link. While the reward is off, it says so and shows neither. It also shows what was promised when you used a code, or what you got, and the friends whose order has not come yet with the promise of each one: a code that was used before this rule says that an order of an advertiser counts too, and it does. Nobody needs an account before |
| `/apply-referral` | Apply a referral code from a friend | Before the first order, also one that an advertiser booked for you, once, and not your own. The answer says what the two get: those numbers stay, whatever changes later. The same code can be used on the dashboard of the web, or in the order window. The code of an affiliate goes only in the order window, and the answer says so |
| `/schedule` | Schedule a boost for a specific time | Set a preferred date/time (UTC) for your order, up to 60 days ahead (`SCHEDULE_MAX_DAYS` in the backend). Same menu, prices, loyalty discount, balance, teams and rules as `/order` |
| `/services` | Browse available boosting services | The categories of the website, and the bundles, with their exact prices of now: a sale crosses out the old price and says until when. The prices are the ones for everybody: a note says that the discount of a loyalty tier comes off when ordering. A service or a bundle done by a team says how many boosters it has. A raid says "From" and what its cheapest seat costs in each region, and that it is sold in its runs. If there are more bundles than fit in the message, it says how many are left on the web |
| `/raids` | See the raid runs that come | A raid is sold by the seat, in runs with a date that an admin schedules on the web (Raid Runs, in the panel). The list says when each one is, how many seats are left, its armor, what its cheapest seat costs and whether its sales are closed, and links to its page. The channel of the runs (`RAIDS_CHANNEL_ID`) has a message for each one, which is edited when something of it changes: the date, the seats and the price of each type, the items that can be paid for on top of a seat, the sale of the raid and until when a seat can be cancelled for its gold. Its message follows the run until it is over, also after its time comes or its raid is turned off, so when a run is cancelled or moved it always says it. Under it there are the buttons of the [boosters of a run](#the-buttons-of-a-raid-run). Without that channel, the runs are here and on the web |
| `/link-character` | Quick-link your WoW character (unverified) | Basic character association |
| `/verify-character` | Verify your WoW character with addon token | Full verification via in-game addon. It gives the code that unlocks the addon, and gives it again to whoever is verified with that character: on a new computer, or after a reset. For another character it says to ask an admin |
| `/my-character` | Show your linked character and verification status | Displays current link info |
| `/set-payout-alt` | Set a different character for gold payouts | The Payout Character: for receiving gold on an alt. Without a name, payouts go to the main one again |
| `/ticket` | Create a support ticket | Opens a private support channel. If Discord does not let the bot open it, because its category is full for example, whoever asked reads it and the admins are called in the channel of their alerts (`SLA_ALERT_CHANNEL_ID`, or `AUDIT_LOG_CHANNEL_ID`). If the staff has answered and nobody writes for 48 hours (`TICKET_INACTIVE_HOURS`), it closes by itself with its transcript, and whoever asked is mentioned 24 hours before. While they wait for an answer it stays open, and the admins are called after 24 hours. The ticket of an order or of a dispute never closes for being quiet: it ends when the order is cancelled, when it is completed and everybody in it is paid (at once if there is nothing to pay), or when the dispute is resolved |
| `/apply-booster` | Apply to become a booster | Submit a booster application. After a no, you can apply again when the web lets you too. One link of Raider.io and one of Warcraftlogs have their own place, with or without https://, and whatever else is in that box goes after the experience. The staff gets it in their channel, with everything that you wrote and the buttons Approve and Reject: the same message as for the ones sent from the web. If Discord was out when it was sent, the message comes when it is back. Those buttons need the permission to manage recruitment of the account on the web, as the panel does. The result is a private message, with the notes of the staff if it is a no. A yes gives the role and a guide with the first steps and what is earned, the same from the web and from those buttons |
| `/apply-advertiser` | Apply to become an advertiser | Submit an advertiser application. It says what each tier earns now. The staff gets it in their channel, with everything that you wrote and the buttons Approve and Reject: the same message as for the ones sent from the web. If Discord was out when it was sent, the message comes when it is back. Those buttons need the permission to manage recruitment of the account on the web, as the panel does. The result is a private message, with the notes of the staff if it is a no. A yes gives the role and a guide with the first steps and what is earned, the same from the web and from those buttons |
| `/recruit` | Get a message to recruit | A text to copy in another server, for boosters, advertisers or customers. The share of the boosters, the tiers of the advertisers, the address of the website and the invitation to the server are the ones of now |
| `/help` | Show the commands that you can use | A list by role: the ones of the boosters, the advertisers and the admins are only for them |
| `/ping` | Check if the bot answers | Shows how long Discord takes |

---

## Booster Commands

All customer commands above are also available to boosters.

| Command | Description | Details |
|---------|-------------|---------|
| `/booster progress` | Post an update of an order in progress | A text, a percentage and a picture if you want (JPG, PNG, GIF or WebP, up to 10 MB, 20 for each order). The picture is a screenshot of the order like the ones uploaded on the web: everybody of the order sees it there and in the ticket. The customer is told in private, on the web and in Discord, and the page of the order shows it at once. If it is refused, nothing is posted and the answer says why |
| `/booster track` | Say which stage your order is at | The stages of the web, up to Waiting for Completion, which tells the admins that it is ready. For whoever does the order, also in a team. The customer and the ticket see it at once |
| `/booster complete` | Complete your order | Once it is at Waiting for Completion, by the rules of the Complete button of the web: before that, the answer says what is missing. The customer is told and can leave a review |
| `/booster available` | Say if you take orders now | It changes if you are suggested to the admins, your place among the candidates for a team, and what your public profile says. You can roll either way, and an admin can still choose you. After an hour it goes back to following your status in Discord (`PRESENCE_MANUAL_OVERRIDE_MINUTES`) |
| `/booster specialties` | Say what you boost | A menu with Mythic+, raids, PvP, leveling and achievements, where what you have said is already chosen. It is saved when you close it, and it is the same list as in Settings on the web. It counts when an admin looks for a booster for an order, and the public profile of a booster shows it. Choose none if you would rather not say it: whoever has never said it has a button for that |
| `/booster my-orders` | View your assigned orders | The ones that are confirmed, in progress and completed, each with its character, its status and your payout |
| `/booster earnings` | View your earnings | What is confirmed and what is pending, how many orders you have done and do now, and the last ones with what each one gave |
| `/my-payouts` | View the payouts to confirm | The ones that wait for you: how much each one is, since when, and if its code has expired. The totals are in `/booster earnings`. If it could not be read, it says so: it is not that there is none |
| `/confirm-payout` | Confirm you received a payout | Marks a payout as received, once its gold was sent: the message of the payout comes then, and again if an admin renews its code. Its button does the same, and the other one, Amount Is Wrong, tells the admin who sent it that you got another amount. Once it is saved, neither of them says that there was an error because Discord refused a message, and doing it again says that it is confirmed and pays nothing twice. If the payout is refused, the answer says why |
| `/invite` | Invite boosters to the team of an order | For the team leader and the admins, only in the order ticket. `/invite @user1 tank @user2 healer`; without a role, the first one that is free. The invitation is a private message with Accept and Decline, and the answer to the command says how each one ended: private messages closed, not in the server, or busy in another order. Without names, it lists the boosters who are not in the team. An admin who does not lead it needs Manage Orders, for this and for `/remove` |
| `/remove` | Take a booster out of the team, or withdraw their invitation | For the team leader and the admins, only in the order ticket. They lose the ticket, or the buttons of the invitation. Once the order has started, only an admin can: whoever is out is not paid, and the order goes back to building its team until somebody takes their place |
| `/start` | Start the boost once every place of the team is accepted | Only for the team leader, in the order ticket |
| `/leave` | Leave the team of an order before it starts | For a member of the team, in the order ticket. The leader cannot leave |
| `/report-session` | Submit addon session stats | Paste `[IBStats:1]` data from addon (`/ib stats export`). It has to be of the character that you linked. It goes to the audit channel of the staff, and if they have none the answer says that nobody got it. A number of it that is not a number, or is negative, is refused, and the answer says which one. The gold sent is what you gave in trades and with the Mail Sender of the addon |
| `/log-trades` | Submit addon trade log | Paste `[IBTrades:1]` data from addon (`/ib tradelog export`). The same rules. The export has the gold in copper, as the game counts it, and the bot shows it in gold |
| `/order-export` | Export order data for addon | Generates Group Inviter + Whisper import strings: everybody is invited, and each customer gets their own message. An addon from before 1.3.0 reads only the first customer. It accepts raid runs too (`RUN-12`): who boosts in it and its customers, each with the character of the run. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |
| `/roster-export` | Export booster roster for addon | Generates Group Inviter roster import string. It accepts raid runs too (`RUN-12`): who boosts in it and its customers, each with the character of the run. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. The addon turns the group into a raid. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |
| `/whisper-export` | Export whisper templates for addon | Generates Buyer Whisperer import string, with a message for each customer. It accepts raid runs too (`RUN-12`): each of its customers reads that it is about to start. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |
| `/close-ticket` | Close a support ticket | For the boosters and the admins, in the ticket |

---

## Advertiser Commands

All customer commands above are also available to advertisers.

| Command | Description | Details |
|---------|-------------|---------|
| `/book-order` | Book an order for a customer | Create orders on behalf of customers. The answer says your cut and the rate that the order keeps. With `collect`, you collect the gold yourself, if an admin has let you in that region and faction (Gold Receivers, on the website): your customer pays your character, and the answer says how much to collect, to keep and to hand over. It is refused, with the reason, while you are late with the gold of another order or owe gold. You are the only one who is paid for bringing the customer to it: an affiliate or a friend who brought them before is paid for the orders that the customer makes. You cannot book one for yourself: order it as a customer. An admin who is no advertiser needs an account on the website with Manage Orders, and earns nothing with it. It is refused if the account of the customer, or your own, is suspended, or if they have three custom orders without a price already |
| `/my-ad-orders` | View orders you've booked | Lists your advertiser order history, with your cut of each order and its rate. The ones whose gold you have come first, with what to hand over and until when |
| `/ad-earnings` | View your advertiser earnings | Shows your earnings, your rate and tier, and what leads to the next one. The rates are the ones of Rates & Rewards in the panel. With the gold that you have still to hand over, and what you owe in the place of what is unpaid |
| `/hand-over` | The gold that you collect for an order | How much to collect, to keep and to hand over, to which character, with which code and until when, as the page of the order says it. Its button is **I Have the Gold** or **I Handed It Over**: it asks once if it is true. The customer hears the first one, and the admins look for the gold after the second. You have 24 hours. Without a number, it lists the orders whose gold you have or have to collect. What you owe is said in all, with where to pay it. It asks for no role: whoever loses the one of the advertisers can still hand over the gold that they have. The order of somebody else comes out as not found. **Copy for the Addon** gives a list of what has to be handed over, of that order or of all of them, for `/ib gold-list` in the game: the addon sends one mail for each order, with its code as the subject |
| `/gold-sent` | Paste the code that the addon gave you after it sent the mails | Paste `[IBSent:1]`, which `/ib gold-list` gives once the mails left. Each mail does what its button does, for whoever can press it: for an advertiser, I Handed It Over; for an admin with Manage Payments, Mark as Sent of the payout that they sent. Each one has its answer, one that is refused does not stop the others, and pasting it twice changes nothing. A payout whose code ran out meanwhile gets another one and is not paid again: a booster gets the new code here, and an advertiser hears that an admin gives it to them. If another admin had opened a payout for the same orders since then, it is cancelled, and they hear not to send it. Gold that no payout waits for is told to the admins. The website takes it too, in the page of the order, My Orders, Booster Payouts and Advertiser Payouts. It asks for no role: the API looks at whose each mail is |
| `/macro-export` | Generate addon import string with service prices | For in-game macro price lists. Uses the sale prices, without the loyalty discount of anybody, and says when those sales end: the macros keep the price after that. Each macro names only the regions where its service is sold, and a service that is sold in none is left out. A raid says "from" and what its cheapest seat costs. If the string does not fit in the message, it comes in a file |
| `/report-session` | Submit addon session stats | Paste `[IBStats:1]` data from addon (`/ib stats export`). It has to be of the character that you linked. It goes to the audit channel of the staff, and if they have none the answer says that nobody got it. A number of it that is not a number, or is negative, is refused, and the answer says which one. The gold sent is what you gave in trades and with the Mail Sender of the addon |
| `/log-trades` | Submit addon trade log | Paste `[IBTrades:1]` data from addon (`/ib tradelog export`). The same rules. The export has the gold in copper, as the game counts it, and the bot shows it in gold |
| `/order-export` | Export order data for addon | Generates Group Inviter + Whisper import strings: everybody is invited, and each customer gets their own message. An addon from before 1.3.0 reads only the first customer. It accepts raid runs too (`RUN-12`): who boosts in it and its customers, each with the character of the run. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |
| `/roster-export` | Export booster roster for addon | Generates Group Inviter roster import string. It accepts raid runs too (`RUN-12`): who boosts in it and its customers, each with the character of the run. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. The addon turns the group into a raid. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |
| `/whisper-export` | Export whisper templates for addon | Generates Buyer Whisperer import string, with a message for each customer. It accepts raid runs too (`RUN-12`): each of its customers reads that it is about to start. That is for its leader, the boosters who go and the admins with Manage Orders, until the run is over or cancelled. Only of the orders that you do or booked, and of any order for an admin with Manage Orders: another one comes out as not found. If it does not fit in the message, it comes in a file |

---

## Admin Commands

All commands from every role above are available to admins, plus the ones below. The role of Discord only shows them: each one
needs the permission of its button or its page on the web, in the account of whoever runs it. Without it, nothing happens and
the answer says which permission is missing: the owner of the website gives it in Users. Being an administrator of the server, or
having made it, gives none. The owner of the website is the account of `OWNER_DISCORD_ID`: they have every permission, and use the
commands without the role. What an admin does is in the history of the order and in the Audit Log with their name.

| Command | Description | Permission and details |
|---------|-------------|---------|
| `/admin orders` | View the orders | Manage Orders. The newest ones, of one status if you choose it |
| `/admin stats`, `/admin summary` | View the figures | Manage Orders. How many orders there are in each status, all of them, the value of the completed ones, the gold received and the Platform Earnings of the panel: what is left after what boosters, advertisers and affiliates earn, and the rewards of the customers. The summary adds the completion rate and the best boosters |
| `/admin assign` | Assign a booster to an order | Manage Orders. Only somebody who is a booster on the website already, and is not suspended: the command gives nobody the role, and says how they become one. Naming somebody else later changes the booster. A paid order starts at once, and one that is not paid starts when it is. The customer, the booster and whoever had the order are told, as from the web, and the ticket of the order changes hands: it is the same one, without whoever had it. The booster of a team is its leader: `/leader` |
| `/admin cancel` | Cancel an order | Manage Orders. The reason goes to the history of the order, where everybody in it reads it, and Discord tells them. The Cancel button of the web has the same field. The notes of the order stay as they are. An order that is cancelled already says so, and nothing changes. If its advertiser collected it, whoever cancels it reads in private if they still have the gold, or what they kept of it |
| `/admin complete` | Mark an order as completed | Manage Orders. The same as Complete on the web |
| `/admin setprice` | Set the price of an order | Manage Payments, as the total of Record Payment. The customer is told each time that it changes, and the payment ticket says it, with how to pay it. A price that the customer has paid already confirms the order, as a payment does, and tells them that. While an advertiser has the gold of the customer the price does not change: first an admin writes down the hand-over. In the ticket of a booster it links to the page of the order instead, and if the payment was marked as sent it asks for nothing |
| `/admin refund` | Give back the gold of a cancelled order, or a part of a seat | Manage Payments, as the refund on the page of the order. A part of a seat goes back once its raid run is closed, and later if a dispute decides it. The gold that a dispute gives back of any other order that is not cancelled is written down on its page, on the website, which needs Manage Orders too. It shows the character, the service and how much, and after the admin says that they traded it back in the game it gives the code of the return, once and only to them. The customer confirms it with `/my-status` or on the page of the order. If the code was lost or its 24 hours are over, the same command replaces it. While the advertiser of the order has some of its gold, it says how much and gives nothing back: all of it goes back at once. Then it says what they kept, and what they owe in all |
| `/admin confirm`, `/admin payout`, `/admin payments` | Record the gold of an order, and view it | Manage Payments, as Record Payment and Transactions. Before it saves anything, `/admin confirm` shows the character, the service, the gold and the code of the order, and asks for the code that came with the gold: it can be pasted, and capitals and spaces do not matter. If it is the one of another order, it is refused. With `code` in the command it asks for nothing else. If the gold came without a code, the admin says so, and the history of the order keeps it. The two buttons of the web ask for the same. The gold that arrives for a cancelled order is written down with it too: the order stays cancelled, and `/admin refund` gives it back. `/admin confirm` records any amount and can change the price, so it does what Record Payment does: the Confirm Payment button of the web, which only accepts the payment that the customer says they sent, asks for Manage Orders. The customer is told of each payment, and of what is left when it is only a part. If the advertiser of the order collects its gold, or did, it asks first who gave it, or `given_by` says it: what the advertiser hands over is the whole order less their commission, and what the customer gives makes it an ordinary order again. A part waits for the rest, and of a cancelled order nothing is given back until all of it is here. What an advertiser kept is in `/admin payments` as **Kept by its advertiser**. What only the website does, as saying that nobody paid or that a hand-over never arrived, has its link in the answer. `/admin payout` writes down what was paid by hand for an order from before Booster Payouts. If an old order names no booster, `booster` says who did it and gets the gold: they are told, and `/admin payments` keeps their name. Nobody writes down a payout to themselves: another admin does it, unless it is the owner of the website. The same goes for the gold of their own order, as its customer or as its advertiser: writing it down, giving it back and changing the price are for another admin, and the command says so before it asks for anything |
| `/admin arrived` | Write down the gold that the addon saw in your mail | Manage Payments. Paste `[IBArrived:1]`, which `/ib arrived` gives in the game: the mails with gold and the code of an order as their subject. Nothing is written down yet: it says of each one whose it is, who sent it and what happens ("The order starts", "30,000g is left to hand over"). The ones that are as they should be are chosen already. The rest say why not: a code of no order, an order that has ended, more gold than what is left, or one that looks like another that somebody wrote down. If the sender is not a character of the advertiser that we know, the admin says who gave it. Then **Write Them Down** does with each one what `/admin confirm` does. The website has the same in Advertiser Payouts and in Transactions, and it takes a longer code |
| `/admin-link` | Override a user's linked character | Manage Users. Force-set character for any user. They get the code that unlocks the addon for it in a private message, or the admin reads it if their messages are closed. The one of the owner of the website is only theirs to change |
| `/applications` | View booster applications | Manage Recruitment. The list of the panel |
| `/announce-prices` | Post macro export in a channel | Manage Catalog. Publishes current price list publicly, with the same macros as `/macro-export`. Tells only you when its sales end |
| `/leader` | Choose another leader for the team of an order | Manage Orders. Only in the order ticket, before or after the start. `/leader @user healer`. Somebody of the team keeps their role; anybody else takes the role of the old leader if you do not say one. The old leader is out and is not paid, the ticket changes hands and everybody is told. The new leader starts the order when the team is complete |
| `/payout-export` | Open the payouts of some orders or raid runs, and get their list for the addon | Manage Payments, as Booster Payouts. For several orders at once, and for raid runs (`RUN-12`): everybody who finished it gets one payout for all of its seats, and the order of a seat alone is not paid. It says who gets a payout, how much and with which character, and how many payouts it opens. If the account of one of them is suspended, it says so first. When the admin says yes, it opens them with the rules of Booster Payouts, which is what reserves their orders, and gives the list for `/ib gold-list` in the game. What they had open already and nobody has sent is in the list too. Each one is paid in the character of `/set-payout-alt`, if they chose one. It says which orders, runs or boosters it leaves out and why: not completed, already paid, with a payout on its way or that another admin opened, without a character, or their own: nobody pays themselves, except the owner of the website. After sending the mails, `/gold-sent` marks them all as sent |
| `/report` | Generate a performance report | Manage Orders. How many orders there are in each status and the value of the completed ones, for everybody in the channel. What the platform earns is only in `/admin stats` |
| `/close-ticket` | Close a support ticket | In the ticket. The web has no button for it, so the role of Discord is enough |

### What the admins read without asking

Whatever the bell of the website tells the admins is said in Discord too, once: in the ticket of the order when the customer has to
read it there, and if not in the channel of their alerts, `SLA_ALERT_CHANNEL_ID`, or `AUDIT_LOG_CHANNEL_ID` without it. All of them
see it there, and who takes care of it. Each one links to the page that the bell opens.

| What | Where | It mentions the role of `ADMIN_ROLE_ID` |
|------|-------|------|
| A customer says that they sent the gold | The ticket of the payment. The channel, if the order has none | Yes |
| The ticket of an order, of its payment or of a dispute could not be opened, or Discord did not answer | The channel | Yes |
| An order is at Waiting for Completion | The channel | Yes |
| The hour of a scheduled order came, and no character receives the gold of its region and faction. It goes on waiting | The channel, once for each hour | Yes |
| An order is late, or stuck | The channel | Yes for a late one |
| The time to complete a team ran out | The ticket of the team, or the channel | Yes |
| Somebody asks for help with `/ticket` and it cannot be opened | The channel | Yes |
| An order was completed and somebody has to be paid for it: who, and how much | The channel, one message for each order | No |
| Somebody has waited for their gold for more than 24 hours: who, how much and since when. And the advertisers who have not handed over the gold of a customer in that time | The channel, once a day | Yes |
| An advertiser says that they handed over the gold of a customer: how much, of which order and to which character. Of several orders at once with the code of the addon, in one message | The channel. Never the ticket: the customer reads it | Yes |
| An admin says with the code of the addon that they sent gold, and no payout waits for it: it was cancelled, or its orders were paid | The channel, once for each payout | Yes |
| An admin gives a customer their gold back from the one of the platform, because the advertiser did not hand it over | The channel | No |
| A booster has three warnings | The channel | No |
| The list of Gold Receivers changed | In private, to the ones who manage the payments | |

A new dispute has a channel of its own, and a new application the one of the applications. If the bot is off, or cannot write in that
channel, the bell of the website has it. The title of the message of a dispute, when it starts and when it ends, opens it on the website:
for the admins of the orders in Orders, Disputes, where they settle it, and for the others in their own disputes. A customer for whom an
admin opened it does not have it there: if it gives them something back, the message that says so opens their order.

The role of an admin is given and taken away in the server, and the website follows it: Users shows it and does not change it.
The characters that receive the gold of the customers are in Payments, Gold Receivers. The quick reply Payment Info of a
support ticket names the ones of the orders that whoever asks has to pay, and says which ones were marked as sent already. An advertiser
who may collect the gold of the orders that they book is in that same page. For those orders, Payment Info only says that it was paid and
starts when an admin has the gold: the boosters read it too.

## The buttons of a raid run

A run has no commands of its own, but for the ones that read its number (`RUN-12`). From the day it is scheduled to the last payout:

| When | Who | What they do |
|------|-----|--------------|
| Days before | An admin | Schedules it on the web, in Raid Runs. `/raids` lists it, and its message comes to the channel of the runs |
| | A customer | **Buy a seat**, and **I Sent the Gold** in the ticket of its payment. An admin confirms it with `/admin confirm` |
| | A booster | **Sign up**. The leader answers in **Manage** |
| The hour before | The leader | `/order-export RUN-12`, and `/ib order` in the game: the addon invites everybody, turns the group into a raid and writes to each customer |
| That night | The leader | **Manage**: **Start**, and **Say how it went** when it ends |
| | Everybody | Reads their own line, and can say **This is not right** |
| After it | An admin | **Manage**, **Close the run**. What goes back to a customer has its receipt with `/admin refund` |
| | An admin | `/payout-export RUN-12`, and `/ib gold-list` in the game. Then `/gold-sent` |
| | A booster | Confirms it with the button of the message, or with `/confirm-payout` |

The message of each run has its buttons, and they work after the bot restarts. What they show is only for whoever presses, and what each one
can do is of the account on the web: they do the same as `/booster/raids` and `/admin/raids`, with the same reasons.

| Button | Who | What it does |
|--------|-----|--------------|
| **Buy a seat** | Everybody but the boosters of the run | Says everything that a customer has to know before they pay: the date, until when a seat is cancelled for its gold, what is left, who gets what and what is not given back. Then it asks for the type of seat, an item if they want one, the class, the faction and the character, and shows the price with the balance that they choose to use. Nothing is ordered before they confirm it. The seat is theirs when its payment is confirmed. It says "Full" when no seat is left and "Sales closed" after its hour |
| **Sign up** | Boosters and admins | Says what the run pays whoever reads it, at least, how long it lasts and what is missing. Then it asks for the class, the specialization, the character, whether it has killed bosses of the raid this week, and a note, which is for the leader. It also corrects what was written while nobody has answered. Whoever an admin named the leader writes theirs here too |
| **My raid** | Whoever signed up or has a seat | A booster reads how they are in the run and what they get for it, with **Edit** (**Add your character**, if an admin named them the leader without it), **Withdraw** or **I can't come**, which asks first. A customer reads how their seat is, who leads the run and who invites them, with **Cancel seat** until the limit of the run (they get everything back) and **I can't come (no gold back)** after it |
| **Manage** | The leader of the run and the admins with the permission of the orders | Who waits, who goes and what is missing. Accept, accept instead of somebody, decline, take out and another specialization. An admin also chooses another leader, reads the payments that wait and the gold that has to go back, changes the number of seats (**Seats**), gives the run another date (**Move**) and cancels it (**Cancel the run**), which gives everything back to its customers. The night of the run is here too: [Start, how it went and Close](#the-night-of-a-run). A role that is full or another armor is a warning, and the number of spots the only limit |
| **This is not right** | Who was in the run | Under the private message that says how it went for them, and in **My raid**. They write what happened, once for each report, and the leader and the admins read it |
| **I can't come** | Who goes | Under the private message of an hour before. A customer who can still cancel is offered that, and does not lose their gold with it |

A seat has a payment ticket, as any other order, which says what was bought and until when it is cancelled. While somebody else says that
they paid for the last seat, the ticket says not to send the gold yet, and when it is free again it says how to pay. Who had made the trade
before they read it can still press **I Sent the Gold**. It closes when the seat is reserved, also without `RAIDS_CHANNEL_ID`, and the customer
gets in the channel of the run. Paid seats are not in the queue, the rolls nor the lists of orders of the bot:
the boosters of the run do them.

If gold comes for a seat that somebody else has, `/admin confirm` says so before it asks for anything, and offers **Give the Gold Back**: the
gold is written down, the order is cancelled, and `/admin refund` gives its customer the receipt. If there is room for one more in the run, an
admin makes it with **Manage**, and confirms the payment. `/admin arrived` says the same of a mail.

### The night of a run

All of it is in **Manage**, and on the page of the run on the web.

1. **Start**, for the leader and the admins, from an hour before. It asks who has not come: whoever cannot play any more is chosen already.
   It needs a leader who is there, two boosters and a seat that is reserved. The orders that nobody paid are cancelled. If a customer said
   that they paid and no admin has checked it, it says how many there are and asks first: after that they have no seat, and their gold goes back.
2. **While they play** the leader takes out who leaves, and accepts somebody else in their place. The run does not stop, and **Sign up** stays open for it.
   Whoever does not finish it is not paid for it.
3. **Say how it went**: how many bosses died, a note for the admins, and then who did not finish it, which customers did not come and what
   happened with each item that was paid for. Each one reads their own line. The leader can correct it (**Correct the report**) until it is closed.
4. **Close the run**, for the admins with Manage Orders. It shows what goes back of each seat, which can be changed (**Change what goes back**), what
   each booster earns, who does not agree and the disputes that are open. An admin who leads the run, is paid for it or has a seat in it does not close it,
   unless it is the owner of the website. If the report changed while they read it, nothing is closed and they read it again. It is final. With no boss dead it can be cancelled
   instead, and everything goes back.

What goes back is worked out by the report: the price of an item that did not drop, and the part of the seat for the bosses that were left. Of a
customer who did not come, or who could not receive their item because of something of theirs, nothing. The gold goes first, which an admin gives in the game
with `/admin refund`, and then the balance, which is in their account at once. After that, only a dispute gives something back. The booster keeps
what was saved for them.

Once every seat is closed, each booster hears once what they earn, and it is one line in Booster Payouts with one code: "RUN-12 (8 seats)". `/payout-export RUN-12` opens
all of them at once. If somebody finished the run and was left out, an admin puts it right on the page of the run on the web, with **Pay them too**.

The private channel of a run (`raid-12`) opens in the category of `RAIDS_CHANNEL_ID` with the first booster who is accepted besides the
leader, or with the first seat. It has who goes and the admins, and one pinned message with all of them. Whoever leaves the run leaves
the channel, and whoever was not in the server gets in when they join. It is deleted a day after the run ends. No price and no payment is
ever written there. If Discord does not let the bot open it, the admins hear it once and it is tried again every 10 minutes.

What everybody hears of a run is kept until Discord says it: if the bot was off, it says it once when it is back. The boosters and the
customers read it in private, and the admins in the channel of their alerts (`SLA_ALERT_CHANNEL_ID`, or `AUDIT_LOG_CHANNEL_ID`).
