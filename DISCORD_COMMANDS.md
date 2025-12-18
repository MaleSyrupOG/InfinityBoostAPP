# WoW Boosting POS - Discord Bot Commands

This document outlines all available Discord slash commands for the WoW Boosting Point of Sale system.

---

## Customer Commands

Commands available to all users for creating and managing orders.

### `/order`
Opens the order creation modal to create a new boost order.
- **Usage:** `/order`
- **Parameters:** None (opens modal form)
- **Modal Fields:**
  - Service (e.g., M+ 15 Key, Heroic Raid, 2100 PvP Rating)
  - Character Name
  - Realm
  - Region (EU, US, KR, TW)
  - Additional Notes (optional)

### `/mystatus`
Check the status of your order(s).
- **Usage:** `/mystatus [order_number]`
- **Parameters:**
  - `order_number` (optional) - Specific order number (e.g., WOW-0001)
- **Behavior:** If no order number provided, shows your most recent order.

### `/myorders`
View your complete order history.
- **Usage:** `/myorders`
- **Parameters:** None
- **Output:** Shows up to 10 most recent orders with status and details.

### `/profile`
View your customer profile with loyalty tier and statistics.
- **Usage:** `/profile`
- **Parameters:** None
- **Output:** Displays:
  - Current loyalty tier (New Customer, Bronze, Silver, Gold, Platinum, Diamond)
  - Current discount percentage
  - Total orders and completed orders count
  - Total gold spent
  - Progress to next tier

### `/referral`
Get your unique referral code to share with friends.
- **Usage:** `/referral`
- **Parameters:** None
- **Output:** Your referral code and instructions for how the referral program works.
- **Reward:** Both referrer and referee get 50,000g bonus when the referred friend completes their first order.

### `/apply-referral`
Apply a referral code from a friend before your first order.
- **Usage:** `/apply-referral <code>`
- **Parameters:**
  - `code` (required) - The referral code you received

### `/quickorder`
Quick access to popular services with preset pricing.
- **Usage:** `/quickorder`
- **Parameters:** None
- **Available Options:**
  - **Mythic+ Dungeons:** M+10, M+15, M+20
  - **Raids:** Normal, Heroic, Mythic
  - **PvP:** 1800 Rating, 2100 Rating

### `/schedule`
Schedule a boost for a specific future time.
- **Usage:** `/schedule`
- **Parameters:** None (opens interactive view)
- **Available Services:**
  - M+15 Key
  - M+20 Key
  - Heroic Raid
  - 1800 Rating

---

## Service Commands

### `/services`
Browse all available boosting services and pricing.
- **Usage:** `/services [category]`
- **Parameters:**
  - `category` (optional) - Filter by category
- **Categories:**
  - `mythic_plus` - Mythic+ Dungeons
  - `raid` - Raid Boosts
  - `pvp` - PvP Services
  - `leveling` - Leveling
  - `achievement` - Achievements
- **Output:** Displays services with EU/US pricing. Includes dropdown to switch categories.

---

## Ticket Commands

### `/ticket`
Create a support ticket for general inquiries or issues.
- **Usage:** `/ticket [reason]`
- **Parameters:**
  - `reason` (optional) - Reason for creating the ticket (default: "General Support")
- **Behavior:** Creates a private channel visible only to you and staff.

### `/closeticket`
Close the current support ticket.
- **Usage:** `/closeticket`
- **Parameters:** None
- **Note:** Must be used inside a ticket channel. Saves transcript before deletion.

---

## Booster Commands

Commands for boosters to manage their assignments and track progress.

### `/booster available`
Toggle your availability status.
- **Usage:** `/booster available`
- **Parameters:** None
- **Requirement:** Must have booster role.

### `/booster myorders`
View your currently assigned orders.
- **Usage:** `/booster myorders`
- **Parameters:** None
- **Output:** Shows up to 10 orders assigned to you (in progress and completed).

### `/booster complete`
Mark an order as completed.
- **Usage:** `/booster complete <order_number>`
- **Parameters:**
  - `order_number` (required) - Order to complete (e.g., WOW-0001)
- **Behavior:**
  - Marks order as completed
  - Notifies customer via DM
  - Deletes ticket channel after 60 seconds

### `/booster progress`
Post a progress update for an order you're working on.
- **Usage:** `/booster progress <order_number> <message> [percent]`
- **Parameters:**
  - `order_number` (required) - Order number
  - `message` (required) - Progress update message
  - `percent` (optional) - Progress percentage (0-100)
- **Behavior:**
  - Posts update to ticket channel with progress bar
  - Sends DM notification to customer

### `/booster earnings`
View your earnings statistics and completed orders.
- **Usage:** `/booster earnings`
- **Parameters:** None
- **Output:** Displays:
  - Total orders completed
  - Orders currently in progress
  - Total gold generated
  - Your earnings (calculated at 70% booster cut)
  - Recent completions

---

## Admin Commands

Commands for administrators to manage orders, payments, and boosters.

### `/admin orders`
View all orders with optional filtering.
- **Usage:** `/admin orders [status]`
- **Parameters:**
  - `status` (optional) - Filter by status
- **Status Options:**
  - `pending` - Awaiting payment
  - `confirmed` - Payment confirmed
  - `in_progress` - Being worked on
  - `completed` - Finished
  - `cancelled` - Cancelled
- **Requirement:** Admin role or administrator permission.

### `/admin assign`
Assign a booster to an order.
- **Usage:** `/admin assign <order_number> <booster>`
- **Parameters:**
  - `order_number` (required) - Order number (e.g., WOW-0001)
  - `booster` (required) - Discord member to assign
- **Behavior:**
  - Updates order status to "in_progress" if confirmed
  - Creates ticket channel for booster and customer
  - Sends DM notifications to both parties

### `/admin confirm`
Confirm payment received for an order and record the transaction.
- **Usage:** `/admin confirm <order_number> <gold_amount> <character_received> <realm_received> [payment_method]`
- **Parameters:**
  - `order_number` (required) - Order number
  - `gold_amount` (required) - Amount of gold received
  - `character_received` (required) - Character that received the gold
  - `realm_received` (required) - Realm of the receiving character
  - `payment_method` (optional) - How gold was received
- **Payment Methods:**
  - `trade` (default) - Direct trade
  - `mail` - In-game mail
  - `auction` - Auction house
  - `other` - Other method
- **Behavior:**
  - Records transaction in database
  - Updates order gold_paid amount
  - Changes status to "confirmed" when fully paid
  - Notifies customer via DM

### `/admin payments`
View payment history for a specific order.
- **Usage:** `/admin payments <order_number>`
- **Parameters:**
  - `order_number` (required) - Order number
- **Output:** Shows all payment transactions with amounts, receiving characters, and dates.

### `/admin stats`
View overall order statistics.
- **Usage:** `/admin stats`
- **Parameters:** None
- **Output:** Displays:
  - Total orders count
  - Breakdown by status (pending, confirmed, in progress, completed)
  - Total gold earned
  - Total gold received

### `/admin cancel`
Cancel an order.
- **Usage:** `/admin cancel <order_number> [reason]`
- **Parameters:**
  - `order_number` (required) - Order number to cancel
  - `reason` (optional) - Reason for cancellation
- **Behavior:**
  - Updates order status to "cancelled"
  - Sends cancellation message to ticket channel
  - Deletes ticket channel after 60 seconds
  - Notifies customer and booster (if assigned) via DM

---

## Utility Commands

### `/report`
Generate a performance report (admin only).
- **Usage:** `/report`
- **Parameters:** None
- **Requirement:** Administrator permission.
- **Output:** Displays:
  - Total orders count
  - Breakdown by status
  - Total gold earned

---

## Interactive Features

### Create Order Button
A persistent "Create Order" button is available in the designated orders channel. Clicking it opens the same order creation modal as `/order`.

### Order Roll System
When an order is confirmed and posted to the orders channel:
1. Boosters with the booster role can click "Roll for Order"
2. A 10-second timer starts on the first roll
3. After timer expires, a random winner is selected from all boosters who rolled
4. Winner is automatically assigned to the order
5. A ticket channel is created for the winner and customer

### Quick Replies (Tickets)
Staff members can use quick reply buttons in ticket channels:
- **Payment Info** - Send payment instructions
- **ETA Info** - Send estimated time information
- **Requirements** - Send boost requirements
- **Starting Soon** - Notify customer boost is starting
- **Completed** - Send completion message
- **Need More Info** - Request additional information

### Add User to Ticket
Staff can add additional users to a ticket channel using the "Add User" button.

---

## Automated Systems

### Payment Deadline
Orders in "pending" status are automatically cancelled after the configured deadline (default: 24 hours) if payment is not received.

### Inactive Ticket Closure
Tickets with no activity are warned at half the inactivity threshold and automatically closed after the full threshold (configurable).

### Weekly Reports
Automatic weekly performance reports are posted every Sunday including:
- Order counts and completion rates
- Total gold earned
- Top booster leaderboard

### Order Status Dashboard
A live-updating dashboard message shows current order statuses (updates every 30 seconds).

---

## Loyalty Tiers

| Tier | Total Spent | Discount |
|------|-------------|----------|
| New Customer | 0g - 99,999g | 0% |
| Bronze | 100,000g - 499,999g | 3% |
| Silver | 500,000g - 999,999g | 5% |
| Gold | 1,000,000g - 4,999,999g | 7% |
| Platinum | 5,000,000g - 9,999,999g | 10% |
| Diamond | 10,000,000g+ | 15% |

---

## Notes

- All order-related commands that display information are ephemeral (only visible to the user who ran the command).
- Admin commands require either the configured admin role or Discord administrator permission.
- Booster commands require the configured booster role.
- DM notifications are sent automatically for key order events (assignment, payment confirmation, completion, cancellation).
