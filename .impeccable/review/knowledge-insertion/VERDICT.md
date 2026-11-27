## verdict

1. **Resolved — P2 public/private presentation:** SavedReplies.tsx now exposes `data-restricted` explicitly. Shared informational tokens style public previews, while the restricted selector retains private amber tokens. The fresh desktop-public-preview.jpg visibly shows a blue “Public article” label in Reply mode; desktop-internal-preview.jpg visibly shows amber “Internal knowledge · private notes only” in the amber Private note composer. The reported public/private distinction is preserved. No regression introduced by this styling correction was found in the scoped source/capture review.

## remaining

Clear for the single scored fix. All seven source hashes match the updated capture manifest. This verdict covers the corrected preview distinction and does not independently rerun browser interactions, the reported build/native tests, the broader accessibility matrix, or live delivery. The prior scoped source review remains the basis for the insertion and draft-marker assessment. This is not full catalogue or production acceptance.

disposition: ship
