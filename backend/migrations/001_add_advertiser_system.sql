-- Migration: Add Advertiser System
-- Date: 2025-12-25
-- Description: Adds advertiser role support, discord_roles storage, and advertiser_id to orders

-- 1. Add 'advertiser' value to userrole enum
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'advertiser';

-- 2. Add discord_roles column to users table for multi-role dashboard access
ALTER TABLE users ADD COLUMN IF NOT EXISTS discord_roles TEXT;

-- 3. Add advertiser_id column to orders table
ALTER TABLE orders ADD COLUMN IF NOT EXISTS advertiser_id UUID REFERENCES users(id);

-- 4. Create index on advertiser_id for faster queries
CREATE INDEX IF NOT EXISTS ix_orders_advertiser_id ON orders(advertiser_id);

-- 5. Create advertiser_payments table (for tracking advertiser payouts)
CREATE TABLE IF NOT EXISTS advertiser_payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    advertiser_id UUID NOT NULL REFERENCES users(id),
    admin_id UUID NOT NULL REFERENCES users(id),
    amount BIGINT NOT NULL,
    payment_code VARCHAR(20) NOT NULL UNIQUE,
    status VARCHAR(50) NOT NULL DEFAULT 'pending',
    order_ids TEXT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    sent_at TIMESTAMP,
    confirmed_at TIMESTAMP,
    expires_at TIMESTAMP
);

-- 6. Create indexes for advertiser_payments
CREATE INDEX IF NOT EXISTS ix_advertiser_payments_advertiser_id ON advertiser_payments(advertiser_id);
CREATE INDEX IF NOT EXISTS ix_advertiser_payments_status ON advertiser_payments(status);
CREATE INDEX IF NOT EXISTS ix_advertiser_payments_payment_code ON advertiser_payments(payment_code);
