## use-named-arguments
Multiline method/constructor calls MUST use named arguments, never positional.
source: vault:style-guide
---
## nullsafe-on-nullable-getter
Never call a method on a nullable getter result; use the nullsafe operator (getX()?->format(...)).
source: vault:style-guide
---
## money-formatter
Use MoneyFormatter::formatCents() from CoreBundle; never inline number_format($x / 100, 2).
source: vault:style-guide
---
## no-raw-hex-tokens
Map design values to existing tailwind.config.js / theme tokens; never introduce a raw hex value.
source: vault:style-guide
---
## camelcase-test-names
Test method names MUST be camelCase, never snake_case.
source: vault:style-guide
---
