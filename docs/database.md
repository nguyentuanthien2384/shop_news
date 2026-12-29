# Nopiko database

[Project overview](../README.md)

The shop and news apps share one Django database. The diagrams use Django's table and column names. Each line shows how many records can be linked. An open circle means the link is optional. A fork means several rows can share the same parent.

## Store and customers

```mermaid
erDiagram
    auth_user ||--o| shop_customerprofile : has
    auth_user ||--o{ shop_favorite : saves
    shop_product ||--o{ shop_favorite : appears_in
    auth_user ||--o{ shop_review : writes
    shop_product ||--o{ shop_review : receives
    auth_user |o--o{ shop_order : places
    shop_order ||--o{ shop_orderitem : contains
    shop_order ||--o{ shop_paymentattempt : tracks
    shop_product ||--o{ shop_orderitem : identifies
    shop_category ||--o{ shop_product : groups
    shop_product ||--o{ shop_product_planting_methods : supports
    shop_plantingmethod ||--o{ shop_product_planting_methods : applies_to

    auth_user {
        int id PK
        string username UK
        string email
        boolean is_active
        boolean is_staff
        boolean is_superuser
    }
    shop_customerprofile {
        int id PK
        int user_id FK, UK
        string name
        string phone
        text address
    }
    shop_category {
        int id PK
        string name UK
        string slug UK
        string description "optional"
        string seo_title "optional"
        string seo_description "optional"
        boolean is_homepage
        string status
        int ordering
    }
    shop_product {
        int id PK
        int category_id FK
        string name UK
        string slug UK
        string seo_title "optional"
        string seo_description "optional"
        string status
        int ordering
        boolean special
        decimal price
        decimal price_sale
        decimal price_real
        int stock "optional"
        int total_sold
        text summary
        text content
        string image
        string image_alt "optional"
    }
    shop_plantingmethod {
        int id PK
        string name UK
        string status
        int ordering
    }
    shop_product_planting_methods {
        int id PK
        int product_id FK
        int plantingmethod_id FK
    }
    shop_favorite {
        int id PK
        int customer_id FK
        int product_id FK
    }
    shop_review {
        int id PK
        int customer_id FK
        int product_id FK
        int rating
        text comment
        boolean is_visible
        datetime updated
    }
    shop_coupon {
        int id PK
        string code UK
        string discount_type
        int value
        int minimum_order
        date expires_on
        boolean is_active
    }
    shop_order {
        int id PK
        int customer_id FK "optional"
        string code UK
        string email
        string name
        text address
        string phone
        int quantity
        string coupon_code
        decimal discount
        decimal shipping_fee
        string payment_method
        string payment_profile
        datetime paid_at
        decimal total
        string status
        datetime created
    }
    shop_paymentattempt {
        int id PK
        int order_id FK
        string reference UK
        string method
        decimal amount
        string transaction_id
        string status
        boolean active
        datetime expires_at
        datetime next_check
    }
    shop_orderitem {
        int id PK
        int order_id FK
        int product_id FK
        int quantity
        decimal price
        decimal total
    }
```

- A signed-in customer can have one delivery profile. Saving a new address leaves earlier orders unchanged.
- A guest order has no customer ID. Deleting an account also clears that link. Matching an email address does not grant access to an order.
- The session cart holds product IDs, quantities and an optional coupon code. Checkout reads current prices and validates the coupon. The order stores the code and amount saved so later coupon changes leave the order total intact.
- Checkout deducts tracked stock and writes the order and items in one transaction. A null stock value disables tracking for that product. Order items keep the price at checkout and protect referenced products from deletion.
- Each order can have one active payment attempt. A provider transaction ID can be confirmed once per payment method. A confirmed online payment records `paid_at` independently of shipping status. COD orders record this time on delivery completion.
- Each customer and product pair is unique in both `shop_favorite` and `shop_review`. Only visible ratings contribute to the product average.
- This diagram shows the user fields used by the shop. Django also manages passwords, sessions, groups, permissions and admin logs.

## Plant guides, store settings and contact forms

```mermaid
erDiagram
    news_category ||--o{ news_article : groups
    news_article ||--o{ news_article_products : features
    shop_product ||--o{ news_article_products : appears_in
    news_article_products {
        int id PK
        int article_id FK
        int product_id FK
    }
    shop_sitesettings {
        int id PK
        string name
        string logo
        string phone
        string email
        string address
        string hours
    }
    news_category {
        int id PK
        string name UK
        string slug UK
        string description "optional"
        string seo_title "optional"
        string seo_description "optional"
        boolean is_homepage
        string layout
        string status
        int ordering
    }
    news_article {
        int id PK
        int category_id FK
        string name UK
        string slug UK
        string seo_title "optional"
        string seo_description "optional"
        string status
        int ordering
        boolean special
        boolean noteworthy
        datetime publish_date
        text content
        string image
        string image_alt "optional"
    }
    news_feed {
        int id PK
        string name UK
        string slug UK
        string status
        int ordering
        string link
    }
    shop_contact {
        int id PK
        string name
        string email
        string phone
        text message
        boolean contacted
        text message_admin
        datetime created
    }
```

`news_feed` stores the source URL. Feed entries come from the cache, the remote feed or the local sample. A contact message can be submitted without an account.

For field definitions and deletion rules, see the [shop models](../shop/models/) and [news models](../news/models/). Use `python manage.py showmigrations` to check the schema applied to your database.

## Orders, support and operations through shop.0040

| Records | Relationship and meaning |
| --- | --- |
| `shop_order`, `shop_orderitem` | The order keeps its initial delivery estimate, any later agreed date, paid time, cumulative refunded amount and test flag. Item rows retain product name, size, pot, cost, discount allocation and care reminder times. A null item discount marks a legacy row. |
| `shop_orderstatushistory`, `shop_paymentattempt` | Status changes belong to one order. Payment attempts store provider facts and separate internal review metadata. A review note never confirms collection. |
| `shop_returnrequest` | One order, optionally one item for delivered orders. A completed refund has its own reference, amount and closing time. The evidence file lives in the private data directory. |
| `shop_stockinspection`, `shop_stockmovement` | A tracked item held after failed delivery gets one inspection. Only resaleable units are returned to available inventory. A movement records the order, product, actor, before and after stock. Older manual adjustments remain unchanged. |
| `shop_supplier`, `shop_product` | Products optionally reference a supplier. Each variant keeps independent price, availability, pot and size. |
| `shop_customerprofile`, `shop_contact`, `shop_contactreply` | Profile and internal note belong to an account. Support contacts may link an account, order, product and assigned staff. Reply records only contain delivered content. |
| `shop_review`, `shop_favorite` | An edited review can put an existing response on hold. Hidden products can be removed from the owner's favorites without displaying unpublished data. |
| `shop_subscriber`, `shop_newsletter`, `shop_newsletterdelivery`, `shop_stockalert` | Delivery is unique per subscriber and newsletter. Audience selection checks the original and latest opt-in dates. Restock alerts are unique per product and email. |
| Order and return email delivery | `mail_attempted` and `mail_sent` record the latest known attempt. Null means unknown or never attempted. A retry sends the current status without replaying business operations. |

Migrations 0037–0040 add fields and an inspection table. Historical discounts, promised dates, email outcomes and manually processed inspections are not reconstructed from today's catalog or settings.
