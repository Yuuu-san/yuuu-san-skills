# Good and Bad Tests

## Good Tests

**Integration-style**: Test through real interfaces, not mocks of internal parts.

```typescript
// GOOD: Tests observable behavior
test("user can checkout with valid cart", async () => {
  const cart = createCart();
  cart.add(product);
  const result = await checkout(cart, paymentMethod);
  expect(result.status).toBe("confirmed");
});
```

Characteristics:

- Tests behavior users/callers care about
- Uses public API only
- Survives internal refactors
- Describes WHAT, not HOW
- One logical assertion per test

## Bad Tests

**Implementation-detail tests**: Coupled to internal structure.

```typescript
// BAD: Tests implementation details
// The fixture's checkout currently calls its private pricing object's sum method.
test("checkout calls the internal sum helper", async () => {
  const { cart, checkout, pricing } = createCheckoutFixture();
  const spy = jest.spyOn(pricing, "sum");
  try {
    await checkout(cart);
    expect(spy).toHaveBeenCalledTimes(1);
  } finally {
    spy.mockRestore();
  }
});
```

Red flags:

- Mocking internal collaborators
- Testing private methods
- Asserting on internal call counts or ordering that callers cannot observe. When the contract promises one notification, observe the count at the receiver. If ordering is part of the protocol, check the order the receiver actually sees.
- Test breaks when refactoring without behavior change
- Test name describes HOW not WHAT
- Verifying through external means instead of interface

```typescript
// BAD: Bypasses interface to verify
test("createUser saves to database", async () => {
  const created = await createUser({ name: "Alice" });
  // This test fixture exposes storage rows, returning null when an ID is absent.
  const row = await testStore.findUserRowById(created.id);
  expect(row?.name).toBe("Alice");
});

// GOOD: Verifies through interface
test("createUser makes user retrievable", async () => {
  const user = await createUser({ name: "Alice" });
  const retrieved = await getUser(user.id);
  expect(retrieved.name).toBe("Alice");
});
```

**Choosing the expected result.** An assertion that compares a result with itself always passes. Copying production logic into the test is a different risk: both sides may contain the same mistake. An independently derived reference implementation, a verified example or a contract can provide a useful expected result.

```typescript
// Weak if this repeats the production algorithm and its assumptions
test("calculateTotal sums line items", () => {
  const items = [{ price: 10 }, { price: 5 }];
  const expected = items.reduce((sum, i) => sum + i.price, 0);
  expect(calculateTotal(items)).toBe(expected);
});

// GOOD: Expected value is an independent, known literal
test("calculateTotal sums line items", () => {
  expect(calculateTotal([{ price: 10 }, { price: 5 }])).toBe(15);
});
```
