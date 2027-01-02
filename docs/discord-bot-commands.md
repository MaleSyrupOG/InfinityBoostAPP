# Discord Bot Commands

All commands are Discord slash commands. Type `/` in any server channel to see them. `bot/tests/test_commands_doc.py` fails if one is
missing here or in `/help`.

The statuses, the stages and the teams have the names, the colours and the icons of the website (`bot/looks.py`), its pages have the
names of its menus (`bot/pages.py`), and every date is shown in the local time of whoever reads it.

Each command has one line in the tables. What it does by its rules is under them, in short points.

## Who sees each command

Discord shows every command to everybody in the server, except `/applications`, `/report` and the ones of `/admin`: those are only
shown to whoever has the Administrator permission. A command that is not hidden looks at who uses it. Whoever cannot use it reads
which role they need, nobody else sees that answer, and nothing is done.

| Who can use it | Commands |
|----------------|----------|
| Everybody | The customer commands |
| Whoever opened a support ticket, in it, and the admins | `/close-ticket` |
| Everybody, for what is theirs | `/hand-over` for the gold of an order that they booked, and `/gold-sent` for the gold that they sent with the addon |
| Whoever has a payout for a boost, with its code | `/confirm-payout`. An advertiser confirms theirs in Payouts, on the website |
| Whoever is in the team of the ticket, and the admins | `/invite`, `/remove`, `/start`, `/leave`, each one with [its rule](#the-rules-of-the-teams) |
| Boosters and admins | The ones of `/booster`, `/my-payouts` |
| Advertisers and admins | `/book-order`, `/my-ad-orders`, `/ad-earnings`, `/macro-export` |
| Boosters, advertisers and admins, with a linked character | `/order-export`, `/roster-export`, `/whisper-export`, `/report-session`, `/log-trades` |
| Admins | The rest: `/admin`, `/applications`, `/report`, `/admin-link`, `/announce-prices`, `/leader`, `/payout-export` |

The roles are the ones of `BOOSTER_ROLE_ID`, `ADVERTISER_ROLE_ID` and `ADMIN_ROLE_ID`: one that is not set is a role that nobody has.
`/help` lists only what each one can use. The owner of the server can hide a command, or show it to some roles only, in Server
Settings, Integrations. The bot lets the owner of the website (`OWNER_DISCORD_ID`) use all of them without any role, but Discord
does not know who that is: without the Administrator permission, the hidden ones have to be shown to them there. The same goes for the
channels of the tickets: they open to the role of `ADMIN_ROLE_ID`, which is the one that they mention, and to the administrators of the
server. `bot/tests/test_who_can_use.py` goes through all of the commands.

---

## Customer Commands

| Command | What it does |
|---------|--------------|
| `/services` | See what we sell, with its prices of now |
| `/raids` | See the raid runs that come, with their dates and the seats that are left |
| `/order` | Order a boost. [Its rules](#the-rules-of-order) are below |
| `/schedule` | Order a boost for a day and an hour (UTC), up to 60 days ahead (`SCHEDULE_MAX_DAYS` in the backend). The rest is as in `/order` |
| `/my-status` | See how your order goes: its stage, its price and who does it |
| `/my-orders` | View your orders |
| `/profile` | View your loyalty tier, its discount and your figures |
| `/referral` | Get your code to bring a friend, with its link and what it gives to the two of you |
| `/apply-referral` | Use the code of a friend, once and before your first order |
| `/link-character` | Link your WoW character |
| `/verify-character` | Verify your character with what `/ib verify` gives in the game, and get the code that unlocks the addon |
| `/my-character` | View your linked character |
| `/set-payout-alt` | Choose another character to receive your gold |
| `/ticket` | Open a private channel to ask the boosters and the admins anything |
| `/close-ticket` | Close that channel, in it |
| `/apply-booster` | Apply to become a booster |
| `/apply-advertiser` | Apply to become an advertiser. It says what each tier earns now |
| `/recruit` | Get a message to look for boosters, advertisers or customers, to paste anywhere |
| `/help` | See the commands that you can use |
| `/ping` | See if the bot answers |

### The rules of `/order`

What it shows:

- A menu takes 25 games or services. With more, it says which ones it shows, and Previous and Next reach the rest.
- The prices are the ones of this customer: the discount of their loyalty tier is in them already, and it says which one.
- A service on sale shows the old price, the new one and until when.
- A service done by a team says how many boosters it has, and that the price is for all of them.
- A service with options to choose links to its page on the web.
- A raid says "From" and what its cheapest seat costs, and leads to its runs: nobody orders one here.
- The form asks for the region and the faction in one list.

Before anything is ordered:

- If the price changes before the order is sent, nothing is bought and a new menu shows the new price.
- Whoever has affiliate or milestone balance, the same one as on the web, gets one more step: how much there is, which balance they
  use, and what they pay, in the lines of the web. Nothing is ordered or taken before they confirm it.
- If the balance changed meanwhile, the order is refused and the message shows the new figures.
- If the balance covers everything, the order is confirmed on its own and has no payment ticket.
- Cancelling the order gives the balance back.
- If the website does not answer, the order can be made already. Whoever orders the same again within a day gets that one, as on the web.
  **Custom Order** and `/book-order` do the same. Of the same form sent twice at once, only the first one makes an order and opens its ticket.
- A suspended account cannot order, here or with any other command.
- Ten orders of any kind that they made themselves can wait for their first payment at once (`UNPAID_ORDERS_PER_CUSTOMER`), a seat of a
  run included. With more, the answer says which ones wait.
- A custom order waits for an admin to write its price. A customer can have three of them waiting at once, whoever asked for them.

The answer lists the price, what comes off it and the total, and leads to the payment ticket, which asks for that gold:

- The ticket says how to pay in the steps of the web: which character gets the gold, the code to whisper and until when.
- **I Sent the Gold** is the button of the page of the order, for whoever ordered. It asks once if they are sure. Then the admins are
  called and no deadline cancels the order. Whoever pays in parts presses it for each one.
- That button works after a restart of the bot. It is there only while there is gold to send and a character that receives it.
- A screenshot helps, and is optional.
- If no character receives the gold of that region and faction yet, the ticket says to wait there. The time to pay starts when there is
  one, and the ticket says then who it is and until when.
- If the advertiser who booked the order collects its gold, the ticket names their character, and nobody calls the admins until there
  is something for them to look for.
- If an admin collects it instead since then, the ticket says whom to pay now. **I Had Already Paid** is for whoever had paid the
  advertiser and had not said it.
- If the ticket cannot be opened, because its category is full for example (Discord takes 50 channels in each one), the answer says so
  and links to the page of the order, and the admins are told.
- If an admin sends the order back to wait for its payment, its ticket says it, or a new one if that was closed.

### The rules of the other customer commands

`/services`
- It has the categories in which something is sold now, and the bundles if there are any.
- The prices are the ones for everybody: a note says that the discount of a loyalty tier comes off when ordering.
- A bundle that does not fit in the message is on the web, and it says how many there are.

`/raids`
- A raid is sold by the seat, in runs with a date that an admin schedules on the web (Raid Runs, in the panel).
- It says when each run is, its armor, the faction of a run of only one, what its cheapest seat costs and whether its sales are closed.
- The channel of the runs (`RAIDS_CHANNEL_ID`) has a message for each one, which is edited when something of it changes, until the run
  is over. Under it there are [its buttons](#the-buttons-of-a-raid-run). Without that channel, the runs are here and on the web.

`/my-status`
- The date to pay before is in the payment ticket and on the page of the order.
- If the advertiser has the gold, it says that the order was paid and starts when an admin has it, or who gives it back if it was
  cancelled. If a dispute gave gold back, it says how much.
- Of a team, how many boosters it has and whether its leader is still looking for them.

`/profile`, `/referral` and `/apply-referral`
- Only the orders of 10,000g or more count for the tier and for the milestones, with the balance that paid a part of them.
- The reward of a friend is a part of the first completed order that they make themselves, for each of the two, up to a limit. The
  numbers are the ones of Rates & Rewards in the panel. While it is off, it says so.
- It counts the gold paid, after discounts and without the balance used. It goes to the milestone balance when that order is completed,
  and is not taken back. An order whose gold all went back before that gives none, and the code counts for the next one.
- An order that an advertiser books for the friend gives no reward and does not use the code up. A code that was used before this rule
  says that such an order counts too, and it does.
- `/referral` also shows what was promised when you used a code, or what you got, and the friends whose order has not come yet.
- `/apply-referral` works once, before the first order, also one that an advertiser booked for you, and not with your own code. The
  numbers that it says stay, whatever changes later. The code of an affiliate goes only in the order window of the web, and only works
  before the first order too: the answer says which of the two it is.

`/link-character`, `/verify-character` and `/set-payout-alt`
- A character, with its realm and its region, is of one person: the one of somebody else is refused, and an admin can change it with
  `/admin-link`. Its name has the 2 to 12 letters of the game.
- `/verify-character` gives the unlock code again to whoever is verified with that character: on a new computer, or after a reset.
- `/set-payout-alt` takes a character of the region of the main one. Without a name, payouts go to the main one again, and so they do if
  the main one changes to a character of another region.

`/ticket` and `/close-ticket`
- If it cannot be opened, whoever asked reads it and the admins are called in the channel of their alerts.
- Whoever opened it closes it, or an admin, with its button or with `/close-ticket`. The boosters read it and answer in it, add people and
  use the quick replies, but do not close it.
- Its transcript goes to the channel of `TRANSCRIPT_CHANNEL_ID`, with all that was said, in files of up to 8 MB. Without that setting nothing
  is left of it. The Audit Log of the website says of each ticket that closes who closed it, whose it was and where its transcript is. Of
  somebody without an account there it does not say who they are: the transcript does.
- If the admins have answered and nobody writes for 48 hours (`TICKET_INACTIVE_HOURS`), it closes by itself with its transcript.
  Whoever asked is mentioned 24 hours before.
- While they wait for an answer it stays open, and the admins are called after 24 hours.
- The ticket of an order or of a dispute never closes for being quiet. It ends when the order is cancelled, when it is completed and
  everybody in it is paid, or when the dispute is resolved.

`/apply-booster` and `/apply-advertiser`
- It is the form of Join Team, in a message that only you see: the same questions as on the website, with the same words.
- It has three choices: Booster, Advertiser and Both. What both ask is asked once, and what you wrote stays if you change the choice.
- With Both, the two applications are sent together: both are saved or none is, and the admins answer each one on its own.
- If one of them waits for an answer already, or you have its role, it says which, and sends the other only if you say so.
- The admins get each one in its channel, with Approve and Reject. Those need the permission to manage recruitment, as in the panel.
- The answer is a private message, with the notes of the admins if it is a no: you can apply again at once. A yes gives the role and a
  guide with the first steps.

---

## Booster Commands

The boosters have all of the customer commands too.

| Command | What it does |
|---------|--------------|
| `/booster available` | Say if you take orders now |
| `/booster specialties` | Say what you boost: Mythic+, raids, PvP, leveling or achievements |
| `/booster my-orders` | View the orders that you boost. One that waits for your answer is the first |
| `/booster track` | Say which stage your order is at |
| `/booster progress` | Tell the customer how your order goes: a text, a percentage and a picture |
| `/booster complete` | Complete your order, once it is at Waiting for Completion |
| `/booster earnings` | View what you have earned, with the numbers of Earnings on the web |
| `/my-payouts` | View the payouts that wait for you to confirm them |
| `/confirm-payout` | Confirm a payout, once you have its gold |
| `/invite` | Invite boosters to the team of an order, in its ticket |
| `/remove` | Take a booster out of the team, or withdraw their invitation, in its ticket |
| `/start` | Start the order once every place of the team is taken, in its ticket |
| `/leave` | Leave the team of an order before it starts, in its ticket |

### The rules of the orders

- `/booster available` changes if you are suggested to the admins, your place among the candidates for a team, and what your public
  profile says. You can roll either way, and an admin can still choose you. After an hour it follows your status in Discord again
  (`PRESENCE_MANUAL_OVERRIDE_MINUTES`).
- `/booster specialties` is the list of Settings on the web. It counts when an admin looks for a booster, and your public profile shows
  it. Choose none if you would rather not say it.
- `/booster track` has the stages of the web, up to Waiting for Completion, which tells the admins that it is ready. It is for whoever
  does the order, also in a team. The customer and the ticket see it at once.
- `/booster progress` takes a JPG, PNG, GIF or WebP of up to 10 MB, 20 for each order. Everybody of the order sees it in the ticket and on
  its page, and the customer is told. If it is refused, nothing is posted and the answer says why.
- `/booster complete` follows the rules of the Complete button of the web: before that stage, the answer says what is missing.
- `/confirm-payout` works once the gold was sent: the message of the payout comes then, and again if an admin renews its code. Doing it
  again pays nothing twice.
- How much it is, which character has the gold and the code are only for whoever gets it: in their private messages, and with **Show My Payout** in
  the ticket of the order. Everybody else who is in the ticket reads that it was sent, and later that it was confirmed.
- What **Show My Payout** opens has two buttons: **Confirm Payout** does the same as the command, and **Amount Is Wrong** tells the admin who sent
  it that you got another amount.
- An advertiser gets the same message in private when the gold of their payout is sent: how much, to which character and its code, which they
  confirm in Payouts, on the website. `/confirm-payout` says so, with the link. The bell of the website says that it was sent, without the code.
  No character is said when it is not known which one has the gold: theirs is in another region than the order, or they changed it since then.

### The rules of the teams

- `/invite`, `/remove`, `/start` and `/leave` work only in the ticket of the order.
- `/invite @user1 tank @user2 healer`, for the leader and the admins. Without a role, the first one that is free. Without names, it
  lists the boosters who are not in the team.
- An invitation is a private message with Accept and Decline, which asks once before it counts. The answer to the command says how each one ended:
  private messages closed, not in the server, or busy in another order.
- `/remove` is for the leader and the admins. Once the order has started, only an admin can: whoever is out is not paid, and the order
  looks for somebody to take their place.
- An admin who does not lead the team needs Manage Orders for these two.
- An admin who boosts can invite themselves to a place that nobody has had. If somebody left the team or was taken out, its leader or another admin
  invites them.
- `/start` is only for the leader. `/leave` is for anybody else in the team.

---

## Advertiser Commands

The advertisers have all of the customer commands too.

| Command | What it does |
|---------|--------------|
| `/book-order` | Book an order for a customer. The answer says your commission and its rate |
| `/my-ad-orders` | View the orders that you have booked, with what each one gives you |
| `/ad-earnings` | View your commissions, your rate and your tier |
| `/hand-over` | View the gold that you collect for an order: how much, to whom and until when |
| `/gold-sent` | Paste the code that `/ib gold-list` gave you after it sent the mails |
| `/macro-export` | Get the prices as macros for the game |

### The rules of the advertisers

`/book-order`
- With `collect`, you collect the gold yourself, if an admin has let you in that region and faction (Gold Receivers, on the website). Your
  customer pays your character, and the answer says how much to collect, to keep and to hand over.
- It is refused, with the reason, while you are late with the gold of another order or owe gold.
- You are the only one who is paid for bringing the customer to it. An affiliate or a friend who brought them before is paid for the
  orders that the customer makes.
- You cannot book one for yourself: order it as a customer.
- It is refused if the account of the customer, or your own, is suspended, or if they have three custom orders without a price already.
- An admin who is no advertiser needs an account on the website with Manage Orders, and earns nothing with it.

`/my-ad-orders` and `/ad-earnings`
- A commission is not done yet, waiting to be paid or paid, as in My Orders on the web.
- The orders whose gold you have come first, with what to hand over and until when.
- `/ad-earnings` says what leads to the next tier. The rates are the ones of Rates & Rewards in the panel, which only the owner of the website
  changes.

`/hand-over`
- It says how much, to which character, with which code and until when, as the page of the order does. Without a number, it lists all.
- **I Have the Gold** and **I Handed It Over** ask once if it is true. The customer hears the first one, and the admins look for the gold
  after the second.
- You have 24 hours. After them you can collect other orders again when an admin writes the gold down, and not before.
- It asks for no role: whoever loses the one of the advertisers can still hand over the gold that they have. The order of somebody else
  comes out as not found.
- **Copy for the Addon** gives the list for `/ib gold-list` in the game, which sends one mail for each order, with its code as the subject.

`/gold-sent`
- Paste `[IBSent:1]`, which `/ib gold-list` gives once the mails left. Each mail does what its button does: for an advertiser, I Handed It
  Over; for an admin with Manage Payments, Mark as Sent.
- Each mail has its answer. One that is refused does not stop the others, and pasting it twice changes nothing.
- A payout whose code ran out meanwhile gets another one and is not paid again. If another admin had opened a payout for the same orders
  since then, that one is cancelled, and they hear not to send it.
- Gold that no payout waits for is told to the admins.
- The website takes it too, in the page of the order, My Orders, Booster Payouts and Advertiser Payouts.

`/macro-export`
- It has the prices of the sales, without the loyalty discount of anybody, and says when those sales end: the macros keep the price
  after that.
- Each macro names only the regions where its service is sold. A raid says "from" and what its cheapest seat costs.

---

## The Commands of the Addon

For the boosters, the advertisers and the admins, with a linked character. Each answer says what to do with its code. If it does not fit
in the message, it comes in a file.

| Command | What it does |
|---------|--------------|
| `/order-export` | Get the invitations and the whispers of some orders, or of a raid run (`RUN-12`) |
| `/roster-export` | Get the invitations of some orders, or of a raid run (`RUN-12`), without the whispers. The addon turns the group into a raid |
| `/whisper-export` | Get a message for each customer of some orders, or of a raid run (`RUN-12`) |
| `/report-session` | Send the figures of your session: paste `[IBStats:1]`, of `/ib stats export` |
| `/log-trades` | Send your trades: paste `[IBTrades:1]`, of `/ib tradelog export` |

What the three that export have in common:

- Each one takes 50 orders or runs at most, and one that is written twice counts once.
- Of an order, only whoever does it or booked it gets it, and any order for an admin with Manage Orders. Another one comes out as not found.
- Of a run, its leader, the boosters who go and the admins with Manage Orders, until it is over or cancelled. It has who boosts in it and its
  customers, each with the character of the run.
- One code is for one region, the one of its first order or run. The answer says which one it is and what goes apart, and which
  booster has their character in another region.
- Each one comes with their faction, if they have said it, and not with the one that `/admin-link` wrote. From version 1.6.0 the addon
  does not invite by itself who plays the other one than whoever invites: it says why, and goes on with the others.
- A customer whom the leader of the run, or whoever exports the order, may not be able to invite reads that they can apply in the Group
  Finder.
- An addon from before 1.3.0 reads only the first customer of `/order-export`.

What the two that paste have in common:

- It has to be of the character that you linked, and it goes to the audit channel of the admins. If they have none, the answer says that
  nobody got it.
- A number that is not a number, or is negative, is refused, and the answer says which one.
- The gold sent is what you gave in trades and with the Mail Sender of the addon.

---

## Admin Commands

The admins have all of the commands above too. The role of Discord only shows the ones of this table: each one needs the permission of its
button or its page on the web, in the account of whoever runs it. Without it, nothing happens and the answer says which permission is
missing: the owner of the website gives it in Users. Being an administrator of the server, or having made it, gives none. The owner of the
website is the account of `OWNER_DISCORD_ID`: they have every permission, and use the commands without the role. Only they give permissions and
change Rates & Rewards, both on the website. What an admin does is in the
history of the order and in the Audit Log with their name.

| Command | Permission | What it does |
|---------|------------|--------------|
| `/admin orders` | Manage Orders | View the 15 newest orders, of one status if you choose it, with how many there are and the link to the others |
| `/admin stats` | Manage Orders | View how many orders there are in each status, the gold received and the Platform Earnings |
| `/admin summary` | Manage Orders | The same, with the best boosters and the completion rate |
| `/admin assign` | Manage Orders | Give an order to a booster, or to another one |
| `/admin cancel` | Manage Orders | Cancel an order, with the reason that everybody in it reads |
| `/admin complete` | Manage Orders | Complete an order, as Complete on the web |
| `/admin setprice` | Manage Payments | Set the price of an order, or change it |
| `/admin confirm` | Manage Payments | Write down the gold that arrived for an order. [Its rules](#the-rules-of-admin-confirm) are below |
| `/admin refund` | Manage Payments | Give back the gold of a cancelled order, or a part of a seat |
| `/admin payout` | Manage Payments | Write down a payout that was made by hand, of an order from before Booster Payouts |
| `/admin payments` | Manage Payments | View the gold of an order: what arrived and what was paid |
| `/admin arrived` | Manage Payments | Write down the gold that the addon saw in your mail |
| `/admin-link` | Manage Users | Link a character to somebody, with its region and its faction |
| `/applications` | Manage Recruitment | View how many applications there are of each kind, and the ten newest ones |
| `/announce-prices` | Manage Catalog | Post the macros of `/macro-export` in this channel, for everybody |
| `/leader` | Manage Orders | Choose another leader for the team of an order, in its ticket |
| `/payout-export` | Manage Payments | Open the payouts of some orders or raid runs (`RUN-12`), and get their list for the addon |
| `/report` | Manage Orders | Post how many orders there are, for everybody in this channel |

### The rules of `/admin confirm`

It does what Record Payment does on the website, so it needs Manage Payments: it writes down any amount and can change the price. The Confirm
Payment button of the web, which only accepts the payment that the customer says they sent, asks for Manage Orders.

- Before it saves anything, it shows the character, the service, the gold and the code of the order, and asks for the code that came with
  the gold. It can be pasted, and capitals and spaces do not matter. The one of another order is refused.
- With `code` in the command it asks for nothing else, unless some gold of the order is written down already: then it says how much, and
  asks if this is other gold.
- If the gold came without a code, the admin says so, and the history of the order keeps it.
- If somebody else wrote more gold meanwhile, nothing is saved and they look at the order again. It is so in `/admin payout` and on the web too.
- The gold that arrives for a cancelled order is written down with it too: the order stays cancelled, and `/admin refund` gives it back.
- The customer is told of each payment, and of what is left when it is only a part.

If the advertiser of the order collects its gold, or did:

- It asks first who gave it, or `given_by` says it. What the advertiser hands over is the whole order less their commission. What the
  customer gives makes it an ordinary order again.
- A part waits for the rest, and of a cancelled order nothing is given back until all of it is here.
- What an advertiser kept is in `/admin payments` as **Kept by its advertiser**.
- What only the website does, as saying that nobody paid or that a hand-over never arrived, has its link in the answer.

Nobody writes down the gold of their own order, as its customer or as its advertiser, nor of an order that they do: writing it down, giving it
back and changing the price are for another admin, unless it is the owner of the website. The command says so before it asks for anything. An
admin does an order if they have it, a place in its team or an invitation to it, or if they rolled for it and the roll is open. And nobody writes down
the gold of a seat of a raid run where they boost or wait for an answer.

All the gold of an order that nobody does yet goes back by cancelling it: writing down a refund of all of it says so, and so does its dispute. If
nobody wrote that gold down when the order was confirmed, an admin with Manage Payments does it once the order is cancelled, and then it goes back
with a code: until then its dispute says that it waits for that. What a dispute decided to give back is written down as always, while a balance still
pays for the order. If nobody wrote down the gold of an order that goes on, or is done, what its dispute gives back is in Refunds to Send all the same:
there an admin records the gold of the order first, or with `/admin confirm`, and then gives that back. If the order is cancelled after that, it stays
there with all of its gold.

### The rules of the other admin commands

`/admin stats` and `/admin summary`
- The Platform Earnings are what is left after what boosters, advertisers and affiliates earn, and the rewards of the customers.
- The completion rate is worked out as in Revenue & Trends: of the orders that ended, how many were completed. Here it is of all time.

`/admin assign`
- Only somebody who is a booster on the website already, and is not suspended. The command gives nobody the role, and says how they get it.
- A paid order starts at once, and one that is not paid starts when it is. Everybody in it is told, as from the web, and its ticket changes hands.
- Whoever said that an order was paid, raised its price after that, or lowered how many boosters share its gold, does not do it: neither with this
  command, nor with a roll, nor in its team.
- An admin gives themselves an order that nobody has. The one of another booster is given to them by another admin, or by the owner.
- The booster of a team is its leader: use `/leader`.

`/admin cancel`
- An order that is cancelled already says so, and nothing changes. The notes of the order stay as they are.
- An order of their own that somebody has begun, or a seat of theirs once its limit to cancel has passed, is cancelled by another admin or
  the owner.
- If its advertiser collected it, whoever cancels it reads in private if they still have the gold, or what they kept of it.

`/admin setprice`
- The customer is told each time that it changes, and the payment ticket says it, with how to pay it.
- A price that the customer has paid already confirms the order, as a payment does.
- While an advertiser has the gold of the customer the price does not change: first an admin writes down the hand-over.
- Whoever does the order does not change its price, and neither does whoever boosts in the run of a seat, or signed up for it: another admin does, or
  the owner.

`/admin refund`
- It shows the character, the service and how much. After the admin says that they traded it back in the game, it gives the code of the return,
  once and only to them. If it was lost or its 24 hours are over, the same command replaces it.
- The customer confirms it with `/my-status` or on the page of the order.
- A part of a seat goes back once its raid run is closed, and later if a dispute decides it. The gold that a dispute gives back of any other
  order that is not cancelled is written down on the website, in Transactions, Refunds to Send.
- While the advertiser of the order has some of its gold, it says how much and gives nothing back: all of it goes back at once.

`/admin payout`
- The order has to be completed, and all that is paid by hand is not more than what its booster earns.
- If an old order names no booster, `booster` says who did it and gets the gold: they are told, and `/admin payments` keeps their name.
- Nobody writes down a payout to themselves, except the owner of the website.

`/admin arrived`
- Paste `[IBArrived:1]`, which `/ib arrived` gives in the game: the mails with gold and the code of an order as their subject.
- Nothing is written down yet: it says of each one whose it is, who sent it and what happens. The ones that are as they should be are
  chosen already, and the rest say why not.
- If the sender is not a character of the advertiser that we know, in the region of the order, the admin says who gave it.
- **Write Them Down** does with each one what `/admin confirm` does. The website has the same in Advertiser Payouts and in Transactions, and
  it takes a longer code.

`/admin-link`
- They get the code that unlocks the addon in a private message, or the admin reads it if their messages are closed.
- If the character was linked to somebody else, they lose it and are told in private, and the answer says who it was. If somebody was only
  paid with it, their payouts go to the character that they linked, and they are told too.
- The one of the owner of the website is only theirs to change.

`/applications`
- It says who asked for both. In the channel of each kind, Reject takes the notes and asks once, as the panel does: the answer cannot be
  changed.

`/announce-prices`
- It tells only you when its sales end.

`/leader`
- `/leader @user healer`, before or after the start. Somebody of the team keeps their role. Anybody else takes the role of the old leader if
  you do not say one.
- The old leader is out and is not paid, the ticket changes hands and everybody is told. The new leader starts the order when the team is
  complete.
- Nobody makes themselves the leader: another admin does it, or the owner. An admin who is in a team does not let it start with fewer either.

`/payout-export`
- It says who gets a payout, how much and with which character, if the account of one of them is suspended, and if they confirmed themselves the gold
  that pays them. When the admin says yes, it opens them with the rules of Booster Payouts and gives the list for `/ib gold-list` in the game.
- Of a run, everybody who finished it gets one payout for all of its seats, and the order of a seat alone is not paid.
- What they had open already and nobody has sent is in the list too. Each one is paid in the character of `/set-payout-alt`, if they chose one.
- A list is for one region: what is of another one waits for the next list.
- It says what it leaves out and why: not completed, already paid, with a payout on its way or that another admin opened, without a character,
  with one in another region than the order, or their own, except for the owner of the website.
- After sending the mails, `/gold-sent` marks them all as sent.

`/report`
- What the platform earns is only in `/admin stats`.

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
| An order is late, or almost: how long it has taken, and how long it was going to take. Its booster reads it in private too, with the link to My Orders | The channel | Yes |
| An order is stuck: its booster has not started it, its roll is over and nobody has it, or there has been no news of it for 6 hours once it has started. A new stage, a `/booster progress` and a screenshot are news. Its booster reads it in private too | The channel | No |
| The time to complete a team ran out | The ticket of the team, or the channel | Yes |
| Somebody asks for help with `/ticket` and it cannot be opened | The channel | Yes |
| An order was completed and somebody has to be paid for it: who, and how much | The channel, one message for each order | No |
| An order that was paid is cancelled: how much gold goes back, and to whom. Not while an advertiser has it. It opens Refunds to Send, in Transactions, or Gold With Advertisers, in Advertiser Payouts, if its advertiser collected it | The channel | Yes |
| A dispute gave back gold that nobody has given yet: how much, to whom, and if the gold of the order has to be written down first. It opens Refunds to Send, in Transactions | The channel | Yes |
| Somebody has waited for their gold for more than 24 hours: who, how much and since when. And the advertisers who have not handed over the gold of a customer in that time | The channel, once a day | Yes |
| An advertiser says that they handed over the gold of a customer: how much, of which order and to which character. Of several orders at once with the code of the addon, in one message | The channel. Never the ticket: the customer reads it | Yes |
| An admin says with the code of the addon that they sent gold, and no payout waits for it: it was cancelled, or its orders were paid | The channel, once for each payout | Yes |
| An admin gives a customer their gold back from the one of the platform, because the advertiser did not hand it over | The channel | No |
| A booster has three warnings | The channel | No |
| The list of Gold Receivers changed | In private, to the ones who manage the payments | |

A new dispute has a channel of its own, and a new application the one of the applications. If the bot is off, or cannot write in that
channel, the bell of the website has it. The title of the message of a dispute, when it starts and when it ends, opens it on the website:
for the admins of the orders in Orders, Disputes, where they settle it, and for the others in their own disputes. One that an admin
opened for a customer, on the page of the order, is one of theirs: they are in its channel, and the bell says that it was opened. If the channel could not be opened, they
get it in private.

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
| The hour before | The leader | `/order-export RUN-12`, and `/ib order` in the game: the addon invites everybody, turns the group into a raid and writes to each customer. Who plays the other faction applies to the raid in the Group Finder, or is a BattleTag friend of whoever invites |
| That night | The leader | **Manage**: **Start**, and **Say how it went** when it ends |
| | Everybody | Reads their own line, and can say **This is not right** |
| After it | An admin | **Manage**, **Close the run**. What goes back to a customer has its receipt with `/admin refund` |
| | An admin | `/payout-export RUN-12`, and `/ib gold-list` in the game. Then `/gold-sent` |
| | A booster | Confirms it with the button of the message, or with `/confirm-payout` |

The message of each run has its buttons, and they work after the bot restarts. What they show is only for whoever presses, and what each one
can do is of the account on the web: they do the same as `/booster/raids` and `/admin/raids`, with the same reasons.

| Button | Who | What it does |
|--------|-----|--------------|
| **Buy a seat** | Everybody but the boosters of the run | Says everything that a customer has to know before they pay: the date, until when a seat is cancelled for its gold, what is left, who gets what and what is not given back. Then it asks for the type of seat, an item if they want one, the class, the faction and the character, and shows the price with the balance that they choose to use. A run of only one faction says it and does not ask for theirs. A customer whom the leader may not be able to invite, because they play the other faction, reads there how they get in. Nothing is ordered before they confirm it. The seat is theirs when its payment is confirmed. It says "Full" when no seat is left and "Sales closed" after its hour |
| **Sign up** | Boosters and admins | Says what the run pays whoever reads it, at least, how long it lasts and what is missing. Then it asks for the class, the faction of their character, the specialization, the character, whether it has killed bosses of the raid this week, and a note, which is for the leader. The faction is the one of the character that they linked, if they do not choose another. A run of only one asks for it only when the form comes with a character whose faction nobody has said. It also corrects what was written while nobody has answered. Whoever an admin named the leader writes theirs here too. An admin who said that a seat of the run was paid does not boost in it, and one who wrote what it pays, if it is not the usual, is put in it by another admin, who makes them its leader or accepts them after that |
| **My raid** | Whoever signed up or has a seat | A booster reads how they are in the run and what they get for it, with **Edit** (**Add your character**, if an admin named them the leader without it, and **Add your faction**, for who signed up before it was asked), **Withdraw** or **I can't come**, which asks first. A customer reads how their seat is, who leads the run and who invites them, or how they get in if the leader may not be able to, with **Cancel seat** until the limit of the run (they get everything back) and **I can't come (no gold back)** after it |
| **Manage** | The leader of the run and the admins with the permission of the orders | Who waits, who goes and what is missing, and who may not be invited by the leader because they play the other faction. Accept, accept instead of somebody, decline, take out and another specialization. Of somebody who cannot be put in the run it says why, in place of the buttons. An admin also chooses another leader (they do not choose themselves if what the leader or the boosters get is not the usual, if they said that a seat was paid, or once the run has started with them in it: another admin, or the owner, does), reads the payments that wait and the gold that has to go back (if they boost in the run, it says that another admin writes that down), changes the number of seats (**Seats**), gives the run another date (**Move**) and cancels it (**Cancel the run**), which gives everything back to its customers. An admin with a seat in it that can no longer be cancelled for gold only delays the run, 3 hours at most: another admin, or the owner, does the rest. The night of the run is here too: [Start, how it went and Close](#the-night-of-a-run). A role that is full or another armor is a warning, and the number of spots the only limit |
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
   Whoever does not finish it is not paid for it. An admin who boosts in the run is made its leader by another one from now on.
3. **Say how it went**: how many bosses died, a note for the admins, and then who did not finish it, which customers did not come and what
   happened with each item that was paid for. Each one reads their own line. The leader can correct it (**Correct the report**) until it is closed.
   An admin can write it too, but not one who has a seat in the run or was in it as a booster without leading it: what they get is worked out with it.
   After it another admin, or the owner, makes them the leader if it has to be them.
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
