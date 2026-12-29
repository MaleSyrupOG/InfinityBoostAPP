import { test, expect } from '@playwright/test';
import { assemblyStatus, customerStatus, orderStatus, teamStatusToShow } from '../src/utils/status';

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
