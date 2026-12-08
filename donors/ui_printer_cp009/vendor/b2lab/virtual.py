"""Sparse .ASIF address map for B2 LiveLab.

The address range is logical; backing bytes are resolved from exact .ASIF
source objects or deterministic recipes. Unknown bytes fail closed.
"""
import bisect
import hashlib
import json


LOGICAL_BYTES = 1_500_000_000_000_000  # 1,500 decimal TB; not physical storage
MAX_READ = 1024 * 1024
MAX_REGIONS = 4096
MAP_KEY = 'b2:virtual:map'


class NeedsBackingData(Exception):
    """Requested logical range has no materializable source or recipe."""


class VirtualSpace:
    def __init__(self, store, objects):
        self.store = store
        self.objects = objects

    def _state(self):
        try:
            state = json.loads(self.store.read(MAP_KEY)[1])
        except KeyError:
            return {'epoch': 0, 'regions': []}
        if not isinstance(state, dict) or not isinstance(state.get('regions'), list):
            raise ValueError('invalid virtual-map state')
        return state

    @staticmethod
    def _bounds(start, length):
        if type(start) is not int or type(length) is not int or start < 0 or length < 1:
            raise ValueError('invalid logical range')
        if start >= LOGICAL_BYTES or length > LOGICAL_BYTES - start:
            raise ValueError('outside 1,500 TB logical namespace')

    def _verify_source(self, logical_id, offset, length):
        if not isinstance(logical_id, str) or not logical_id.startswith('b2/source/'):
            raise ValueError('source must be exact .ASIF source object')
        if type(offset) is not int or offset < 0:
            raise ValueError('invalid source offset')
        try:
            manifest = self.objects.get_manifest(logical_id)['manifest']
        except KeyError as err:
            raise NeedsBackingData('missing .ASIF source') from err
        if length > manifest['size'] - offset:
            raise NeedsBackingData('source does not cover logical extent')

    def place_source(self, logical_id, length):
        """Place a real versioned source in free logical space without allocating gaps."""
        if type(length) is not int or length < 0:
            raise ValueError('invalid source length')
        if length == 0:
            return None
        self._verify_source(logical_id, 0, length)
        state = self._state()
        for r in state['regions']:
            if r['kind'] == 'REF' and r['source'] == logical_id and r['length'] == length \
                    and r['source_offset'] == 0:
                return {'start': r['start'], 'length': length, 'epoch': state['epoch']}
        start = 0
        for region in state['regions']:
            if region['start'] - start >= length:
                break
            end = region['start'] + region['length']
            start = (end + 4095) & ~4095
        result = self.map(start, length, 'REF', source=logical_id,
                          expected_epoch=state['epoch'])
        return {'start': start, 'length': length, 'epoch': result['epoch']}

    def map(self, start, length, kind, *, value=None, step=None,
            source=None, source_offset=0, patch=None, patch_offset=0,
            expected_epoch=None):
        self._bounds(start, length)
        if kind not in ('FILL', 'SEQ', 'REF', 'XOR'):
            raise ValueError('unrecognized recipe')
        if kind in ('FILL', 'SEQ'):
            if type(value) is not int or not 0 <= value <= 255:
                raise ValueError('byte seed required')
            if kind == 'SEQ' and (type(step) is not int or not 0 <= step <= 255):
                raise ValueError('byte step required')
        if kind in ('REF', 'XOR'):
            self._verify_source(source, source_offset, length)
            if kind == 'XOR':
                self._verify_source(patch, patch_offset, length)
        state = self._state()
        if expected_epoch is not None and expected_epoch != state['epoch']:
            raise ValueError('stale virtual-map epoch')
        regions = state['regions']
        if len(regions) >= MAX_REGIONS:
            raise ValueError('virtual-map region quota exceeded')
        starts = [r['start'] for r in regions]
        at = bisect.bisect_left(starts, start)
        if (at and regions[at-1]['start'] + regions[at-1]['length'] > start) or \
                (at < len(regions) and start + length > regions[at]['start']):
            raise ValueError('overlapping virtual extent; use a new namespace/version')
        region = {'start': start, 'length': length, 'kind': kind}
        if kind in ('FILL', 'SEQ'):
            region['seed'] = value
            if kind == 'SEQ':
                region['step'] = step
        else:
            region['source'] = source
            region['source_offset'] = source_offset
            if kind == 'XOR':
                region['patch'] = patch
                region['patch_offset'] = patch_offset
        regions.insert(at, region)
        state['epoch'] += 1
        self.store.write(MAP_KEY, json.dumps(state, sort_keys=True, separators=(',', ':')).encode())
        return {'epoch': state['epoch'], 'region': region}

    def read(self, start, length):
        if type(length) is not int or length < 1 or length > MAX_READ:
            raise ValueError('read length must be 1..1MiB')
        self._bounds(start, length)
        regions = self._state()['regions']
        starts = [r['start'] for r in regions]
        pos = start
        end = start + length
        out = bytearray()
        while pos < end:
            at = bisect.bisect_right(starts, pos) - 1
            if at < 0 or pos >= regions[at]['start'] + regions[at]['length']:
                raise NeedsBackingData('unmapped logical address')
            region = regions[at]
            inner = pos - region['start']
            count = min(end - pos, region['length'] - inner)
            kind = region['kind']
            if kind == 'FILL':
                chunk = bytes([region['seed']]) * count
            elif kind == 'SEQ':
                chunk = bytes((region['seed'] + (inner+i)*region['step']) & 255
                              for i in range(count))
            else:
                try:
                    chunk = self.objects.read_range(
                        region['source'], region['source_offset'] + inner, count)
                    if kind == 'XOR':
                        delta = self.objects.read_range(
                            region['patch'], region['patch_offset'] + inner, count)
                        chunk = bytes(a ^ b for a, b in zip(chunk, delta))
                except (KeyError, FileNotFoundError) as err:
                    raise NeedsBackingData('missing source or residual') from err
            if len(chunk) != count:
                raise NeedsBackingData('truncated backing range')
            out.extend(chunk)
            pos += count
        return bytes(out)

    def receipt(self, start, length, expected=None):
        data = self.read(start, length)
        digest = hashlib.sha256(data).hexdigest()
        return {'logical_start': start, 'materialized_bytes': len(data),
                'sha256': digest, 'epoch': self._state()['epoch'],
                'matches_expected': None if expected is None else digest == expected,
                'mode': 'exact local readback, not physical network throughput'}

    def stats(self):
        state = self._state()
        return {'logical_address_range_bytes': LOGICAL_BYTES,
                'mapped_recipe_bytes': sum(r['length'] for r in state['regions']),
                'regions': len(state['regions']), 'epoch': state['epoch'],
                'materialized_bytes_in_this_call': 0,
                'note': 'Logical range and known recipes are not physical capacity or universal compression'}
