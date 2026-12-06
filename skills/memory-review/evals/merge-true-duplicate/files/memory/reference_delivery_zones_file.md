---
name: reference_delivery_zones_file
description: "Where the delivery zones are stored"
metadata:
  type: reference
---

Delivery zones live in `data/zones.json` in the site repository. Each zone has a postcode prefix, a fee and a cut-off time. The checkout page reads this file at build time.
