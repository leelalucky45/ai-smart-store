-- Switch the original sample products from US dollars to Indian rupees.
-- Safe to run more than once: only prices still below 300 are changed. Every old
-- dollar price was below 300, and every rupee price except the shuttlecock (99) is
-- above it, so later price changes made in the admin page are kept.
-- Price is not part of the embeddings, so nothing needs re-embedding.

update products p
set price = v.price
from (values
    ('Countertop Blender', 2499.00),
    ('Carbon Steel Wok', 1299.00),
    ('Wooden Chopping Board', 499.00),
    ('Stainless Steel Lunch Box', 799.00),
    ('Compact Microwave Oven', 6499.00),
    ('Indoor Plant with Metal Stand', 1499.00),
    ('Vintage Table Lamp', 1999.00),
    ('Family Tree Photo Frame', 899.00),
    ('Hanging Egg Chair', 12999.00),
    ('Cherry Wood Bedside Table', 7999.00),
    ('Basketball', 999.00),
    ('Football', 699.00),
    ('Tennis Racket', 2499.00),
    ('Volleyball', 799.00),
    ('Feather Shuttlecock', 99.00),
    ('Smart Speaker', 4499.00),
    ('Wireless Neckband Earphones', 1999.00),
    ('Phone Tripod Stand', 599.00),
    ('LED Ring Light with Stand', 1299.00),
    ('Wireless Charging Pad', 1499.00),
    ('Brown Leather Strap Watch', 3499.00),
    ('Aviator Sunglasses', 1199.00),
    ('White Faux Leather Backpack', 1599.00),
    ('Retro Running Trainers', 3999.00),
    ('Red Plaid Shirt', 1099.00)
) as v (name, price)
where p.name = v.name
  and p.price < 300
  and p.price <> v.price;
