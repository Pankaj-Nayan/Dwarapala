# gateway/merchant_validation/: Merchant Validation

Planned: verify the requested payee against the **trusted merchant registry** (not against listing content). Canonicalize identifiers, detect spoofing and look-alike characters, and confirm the payee is the one authorized in the mandate. Returns facts to the policy engine and does not decide.

> Status: placeholder (Phase 0). Implementation: Phase 2. See [docs/SECURITY_DESIGN.md §6](../../docs/SECURITY_DESIGN.md).
