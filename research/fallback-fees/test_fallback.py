"""Offline R1 wallet sizing fixtures for stateless fallback.

Run python3 test_fallback.py [path/to/shrincs_vectors.json]
PIN-R1-net-node, src/test/data/shrincs_vectors.json, zero-based rows below
https://github.com/shrincsnet/bitcoin-dev/blob/d8b78453361927175ce9c3c4465bd9294659f26a/src/test/data/shrincs_vectors.json

FND-003256 and GRV-006748 already cover the 5229 WU size difference.
FND-021776 describes fee budgeting with a 1563-byte stateful signature.
Here we check transaction-wide rounding and every subset of switched inputs
for one through eight inputs at both sizes. Only the 548-byte starting
size has matching key/message/context pairs in the pinned data. The 1563
case uses a measured length with a synthetic switch. No wallet execution,
signature verification, broadcast, relay prediction or new defect claim.
"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

SHA256 = 'd059dde3bba7b656e95b059866f5c094914ae93817d8eae2fd8cfd27c556387c'
# Zero-based source row IDs and raw signature sizes, excluding the sighash byte.
PAIRS = [(1, 7, 548, 5777), (2, 8, 548, 5777)]

def extract(path):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("unexpected vector file hash")
    vectors = json.loads(data)
    if not any(v['valid'] and len(bytes.fromhex(v['sig'])) == 1563 for v in vectors):
        raise ValueError('missing 1563-byte reference signature')
    pairs = []
    for i, left in enumerate(vectors):
        for j, right in enumerate(vectors):
            if not (left['valid'] and right['valid']):
                continue
            if any(left[k] != right[k] for k in ('pubkey', 'msg', 'ctx')):
                continue
            a, b = (bytes.fromhex(v['sig']) for v in (left, right))
            if a[0] != 255 and b[0] == 255:
                pairs.append((i, j, len(a), len(b)))
    return pairs

def item(n):
    if not 0 <= n <= 65535:
        raise ValueError(n)
    prefix = bytes([n]) if n < 253 else b'\xfd' + n.to_bytes(2, 'little')
    return prefix + bytes(n)

def weight(raw_sizes, extra=0):
    """Inert transaction, single output, three witness elements per input."""
    n = len(raw_sizes)
    if not 1 <= n < 253 or not 0 <= extra <= 3:
        raise ValueError('outside fixture range')
    base = (bytes(4) + bytes([n]) + (bytes(36) + item(0) + bytes(4))*n
            + b'\x01' + bytes(8) + item(34) + bytes(4))
    witness = b''.join(b'\x03' + item(size+1) + item(51+extra) + item(33)
                       for size in raw_sizes)
    return 4*len(base) + 2 + len(witness)

def vbytes(w):
    return (w + 3)//4

class Fallback(unittest.TestCase):
    def test_one_input(self):
        for i, j, a, b in PAIRS:
            with self.subTest(rows=(i, j)):
                self.assertEqual((weight([a]), weight([b])), (1017, 6246))
                self.assertEqual((vbytes(weight([a])), vbytes(weight([b]))), (255, 1562))

    def test_round_after_summing(self):
        self.assertEqual([vbytes(weight([5777], k))-vbytes(weight([548], k))
                          for k in range(4)], [1307, 1307, 1307, 1308])
        self.assertEqual(vbytes(weight([5777]*4))-vbytes(weight([548]*4)), 5229)

    def test_mixed_inputs(self):
        # Exercise every fallback subset, including no switch and all switch.
        for n in range(1, 9):
            initial = weight([548]*n)
            worst = weight([5777]*n)
            for mask in range(1 << n):
                sizes = [5777 if mask & (1 << k) else 548 for k in range(n)]
                actual = weight(sizes)
                self.assertEqual(actual, initial + 5229*sizes.count(5777))
                self.assertLessEqual(actual, worst)
                self.assertEqual(vbytes(actual) > vbytes(initial), bool(mask))

    def test_depth_64_fee_budget(self):
        # Model only the sizes from FND-021776 in this fixture layout.
        self.assertEqual(weight([1563]), 2032)
        for n in range(1, 9):
            budget = weight([1563]*n)
            for mask in range(1 << n):
                sizes = [5777 if mask & (1 << k) else 1563 for k in range(n)]
                final = weight(sizes)
                expected = budget + 4214*sizes.count(5777)
                self.assertEqual(final, expected)
                self.assertEqual(vbytes(final), -(-expected // 4))
                self.assertLessEqual(final, weight([5777]*n))

if __name__ == '__main__':
    if len(sys.argv) == 2 and not sys.argv[1].startswith('-'):
        measured = extract(sys.argv.pop())
        if measured != PAIRS:
            raise ValueError(measured)
        print('Matched source pairs', measured)
    unittest.main()
