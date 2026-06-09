## service-wraps-repo
Voters/controllers/commands/subscribers/Application-layer classes go through the domain Service (get* methods), never inject a Repository directly.
source: vault:style-guide
---
## deny-access-with-message
Use denyAccessUnlessGranted($attr, $subject, $message); never isGranted + manual throw.
source: vault:style-guide
---
## no-domain-logic-duplication
One source of truth for domain logic; do not keep a readable PHP calculator alongside an optimized SQL one.
source: vault:style-guide
---
## bulk-sql-subscriber
Doctrine onFlush/postFlush subscribers must use a single SQL aggregate-upsert (recalculateMany(int[])), never a per-entity find+recalc loop.
source: vault:style-guide
---
## no-union-use-interface
Replace EntityA | EntityB parameters with an interface both implement.
source: vault:style-guide
---
