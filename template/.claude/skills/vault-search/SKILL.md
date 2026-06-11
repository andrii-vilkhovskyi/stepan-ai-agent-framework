---
name: vault-search
description: Fast search across the Obsidian vault using multiple strategies. Use when you need to find notes matching a query without reading every file.
allowed-tools: Bash Read Glob Grep
context: fork
---

Search Obsidian vault efficiently. Follow cascade — stop when results found.

## Search Cascade (cheapest to most expensive)

### Step 1: MOC Navigation (~200 tokens)

Read `$VAULT_PATH/_index/MOC.md`, scan for search term in headings and links.

### Step 2: Tag Search (~300 tokens per grep)

```
# Use the Grep tool:
pattern: "tags:.*<search-term>"
path: $VAULT_PATH
output_mode: files_with_matches
```

### Step 3: Alias Search (~300 tokens per grep)

```
# Use the Grep tool:
pattern: "aliases:.*<search-term>"
path: $VAULT_PATH
output_mode: files_with_matches
```

### Step 4: Title/Frontmatter Search (~300 tokens)

```
# Use the Grep tool:
pattern: "title:.*<search-term>"
path: $VAULT_PATH
output_mode: files_with_matches
```

### Step 5: Full-Text Search (last resort, most expensive)

```
# Use the Grep tool:
pattern: "<search-term>"
path: $VAULT_PATH
output_mode: files_with_matches
head_limit: 10
```

## After Finding Files

1. Read frontmatter + one-line summary first (`limit: 20` on Read)
2. Check `status` tag — skip `status/deprecated` unless asked
3. Full read only if summary confirms relevance
4. Follow `related:` links for richer context (max 2 hops)

## Token Budget

- Grep call: ~200-400 tokens
- Limited Read (20 lines): ~300 tokens
- Full Read: ~500-2000 tokens depending on note size
- Total search: under 2,000 tokens for typical queries
