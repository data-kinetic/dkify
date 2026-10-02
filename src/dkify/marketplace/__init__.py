"""Marketplace plugins (spec 016): versioned plugins installed from git marketplaces.

The formats live in their own modules: `hashing` (the content hash), `index`
(`dk.marketplace.v1`), `plugin` (`dk.plugin.v1`) and `lock` (`dk.lock.v1`). Callers import
the submodule they need, as `dkify.scaffold` does; this file re-exports nothing, so no later
change has to edit a shared barrel. [NOLOG]
"""
