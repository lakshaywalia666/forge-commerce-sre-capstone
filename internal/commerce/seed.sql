-- Synthetic catalogue. Re-running this file does NOT restore sold stock or
-- overwrite existing prices, so launcher restarts preserve business state.
INSERT INTO commerce.products (id, sku, name, unit_price_minor, currency) VALUES
    ('11111111-1111-4111-8111-111111111111', 'FORGE-NOTEBOOK', 'Forge Lab Notebook', 49900, 'INR'),
    ('22222222-2222-4222-8222-222222222222', 'FORGE-CABLE', 'Ethernet Patch Cable', 29900, 'INR'),
    ('33333333-3333-4333-8333-333333333333', 'FORGE-ADAPTER', 'USB-C Lab Adapter', 149900, 'INR')
ON CONFLICT (id) DO NOTHING;

INSERT INTO commerce.inventory (product_id, available) VALUES
    ('11111111-1111-4111-8111-111111111111', 20),
    ('22222222-2222-4222-8222-222222222222', 50),
    ('33333333-3333-4333-8333-333333333333', 10)
ON CONFLICT (product_id) DO NOTHING;
