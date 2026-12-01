# Deepening

How to deepen a cluster of shallow modules safely, given its dependencies. Assumes the vocabulary in [module design principles](module-design.md): **module**, **interface**, **seam**, **adapter**.

## Dependency categories

When assessing a candidate for deepening, classify its dependencies. The category guides how to test the behavior and which dependency interactions still need separate verification.

### 1. In-process

Pure computation and in-memory state can be tested in process. Combine modules only when the callers, shared invariants or actual changes show that a common interface hides meaningful complexity. Independent operations can stay separate.

### 2. Local-substitutable

A local database or in-memory filesystem can exercise behavior under controlled conditions. Check which semantics the stand-in reproduces. Preserve public protocols that callers actually use, such as a caller-supplied stream. Keep a replacement point private when only the implementation needs it.

### 3. Remote service owned by the team

Use the existing client or protocol when it already expresses the contract. If real variation or a shared caller contract warrants a port, the production transport and a local receiver can implement it. Observe outgoing data or effects at the receiver. Verify network delivery, serialization and remote processing at their actual boundary when required and authorized.

### 4. Third-party service

Use the provider's existing client or an injected adapter according to what the callers need. For local rules, a deterministic test double can model relevant responses and failures. For claims about provider behavior, use its authorized test environment or report which interaction is unverified. Introducing a new public interface requires a caller or protocol need in any of these categories.

## Seam discipline

- A second justified adapter is evidence of real variation. A host protocol or external caller can already require a seam with one implementation. For a proposed port, identify the contract or actual variation it serves before introducing indirection.
- **Internal seams vs external seams.** A deep module can have internal seams (private to its implementation, used by its own tests) as well as the external seam at its interface. Don't expose internal seams through the interface just because tests use them.

## Testing strategy: replace, don't layer

- Map old tests to observable behaviors first. Retire a redundant test only after the replacement is proven to cover its regression and removal is authorized. Keep independent coverage.
- Write new tests at the deepened module's interface. The **interface is the test surface**.
- Tests assert on observable outcomes through the interface, not internal state.
- Tests should survive internal refactors, since they describe behaviour, not implementation. If a test has to change when the implementation changes, it's testing past the interface.
