import { test, expect } from '@playwright/test';
import { DISPUTE_CATEGORIES, TIER_COLORS, assemblyStatus, customerStatus, orderStatus, refundToShow, stateOf, teamStatusToShow, type StateOf } from '../src/utils/status';

test('each order status has its own label and color', () => {
  const states = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'];
  expect(states.map(state => orderStatus(state).label))
    .toEqual(['Pending', 'Confirmed', 'Rolling', 'In Progress', 'Completed', 'Cancelled']);
  expect(new Set(states.map(state => orderStatus(state).className)).size).toBe(states.length);
});

test('orders and teams share the color of a common status', () => {
  for (const state of ['in_progress', 'completed']) {
    expect(assemblyStatus(state).className).toBe(orderStatus(state).className);
  }
});

test('an unknown status stays readable', () => {
  expect(orderStatus('on_hold').label).toBe('On Hold');
});

test('customers read plain labels with the same color', () => {
  expect(['pending', 'confirmed', 'rolling', 'completed'].map(state => orderStatus(state, 'customer').label))
    .toEqual(['Pending Payment', 'Payment Confirmed', 'Finding Booster', 'Completed']);
  expect(orderStatus('rolling', 'customer').className).toBe(orderStatus('rolling').className);
});

test('a customer with nothing to pay yet does not read that a payment is pending', () => {
  // One of 0g, and one that waits for its price: its total is 0 until then.
  expect(customerStatus({ status: 'pending', total_gold: 0 })).toEqual(orderStatus('pending'));
  expect(customerStatus({ status: 'pending', total_gold: 1 })).toEqual(orderStatus('pending', 'customer'));
  for (const status of ['confirmed', 'rolling', 'in_progress', 'completed', 'cancelled']) {
    expect(customerStatus({ status, total_gold: 0 })).toEqual(orderStatus(status, 'customer'));
  }
});

test('the team status shows only while it adds to the order status', () => {
  expect(teamStatusToShow({ status: 'confirmed', assembly_status: 'assembling' })).toBe('assembling');
  expect(teamStatusToShow({ status: 'completed', assembly_status: 'completed' })).toBeNull();
  expect(teamStatusToShow({ status: 'pending', assembly_status: null })).toBeNull();
  // Nobody builds the team of an order that takes nobody.
  expect(teamStatusToShow({ status: 'cancelled', assembly_status: 'assembling' })).toBeNull();
  expect(teamStatusToShow({ status: 'pending', assembly_status: 'ready' })).toBeNull();
});

/** Yellow waits, green is done or paid, red went wrong and grey is off or over. */
const colourOf = (kind: StateOf, status: string) => /bg-(\w+)-500/.exec(stateOf(kind, status).className)![1];

test('each kind of state has one name and one colour', () => {
  for (const [kind, states] of Object.entries({
    refund: {
      pending: ['Pending Refund', 'yellow'], awaiting_confirmation: ['Awaiting Confirmation', 'yellow'], expired: ['Code Expired', 'red'], refunded: ['Refunded', 'green'],
      partly_refunded: ['Partly Refunded', 'green'],
    },
    to_check: { payment: ['Payment to Check', 'yellow'], hand_over: ['Hand-over to Check', 'yellow'] },
    sla: { warning: ['At Risk', 'yellow'], critical: ['Almost Late', 'orange'], breached: ['Late', 'red'], resolved: ['Resolved', 'green'] },
    on_off: { on: ['On', 'green'], off: ['Off', 'gray'] },
    partner: { active: ['Active', 'green'], revoked: ['Revoked', 'gray'] },
    user: { active: ['Active', 'green'], banned: ['Banned', 'red'] },
    review: { public: ['Public', 'green'], private: ['Private', 'gray'], hidden: ['Hidden', 'red'], edited: ['Edited', 'gray'] },
    debt: { owes: ['Owes', 'orange'] },
    earning: { not_done: ['Not done yet', 'gray'], pending: ['Not paid yet', 'yellow'], confirmed: ['Paid', 'green'] },
  } as Record<string, Record<string, [string, string]>>)) {
    for (const [status, [name, colour]] of Object.entries(states)) {
      expect([stateOf(kind as StateOf, status).label, colourOf(kind as StateOf, status)], `${kind} ${status}`).toEqual([name, colour]);
    }
  }
});

test('what a dispute is about, how much it presses and how it ended have their names in one list', () => {
  expect(DISPUTE_CATEGORIES).toEqual({
    service_quality: 'Service Quality', wrong_service: 'Wrong Service', communication: 'Communication', timing: 'Timing', payment: 'Payment', account_issue: 'Account Issue',
    behavior: 'Behavior', other: 'Other',
  });
  expect([1, 2, 3].map((priority) => stateOf('priority', String(priority)).label)).toEqual(['Low', 'Medium', 'High']);
  expect(['full_refund', 'partial_refund', 'redo_service', 'booster_warning', 'booster_suspended', 'no_action', 'customer_banned'].map((end) => stateOf('resolution', end).label))
    .toEqual(['Full Refund', 'Partial Refund', 'Redo Service', 'Booster Warning', 'Booster Suspended', 'No Action Needed', 'Customer Banned']);
});

test('gold that a completed order gave back is a part of it for the admins, and its customer reads a completed order', () => {
  const refund = (status: string) => ({ status });
  for (const status of ['pending', 'awaiting_confirmation', 'expired']) {
    for (const order of ['cancelled', 'completed']) for (const who of ['staff', 'customer'] as const) expect(refundToShow({ status: order, refund: refund(status) }, who)).toBe(status);
  }
  expect(refundToShow({ status: 'cancelled', refund: refund('refunded') })).toBe('refunded');
  expect(refundToShow({ status: 'cancelled', refund: refund('refunded') }, 'customer')).toBe('refunded');
  expect(refundToShow({ status: 'completed', refund: refund('refunded') })).toBe('partly_refunded');
  expect(refundToShow({ status: 'completed', refund: refund('refunded') }, 'customer')).toBeNull();
  for (const without of [{ status: 'cancelled' }, { status: 'cancelled', refund: null }]) expect(refundToShow(without)).toBeNull();
});

test('each tier has a colour of its own', () => {
  const tiers = ['bronze', 'silver', 'gold', 'platinum', 'diamond'];
  expect(Object.keys(TIER_COLORS)).toEqual(tiers);
  expect(new Set(tiers.map((tier) => TIER_COLORS[tier])).size).toBe(tiers.length);
});
