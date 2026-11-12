// Frontend tests
import assert from 'node:assert/strict';
import test from 'node:test';
import { validCoordinates, matchingLocation, markerCategory, offenseName, isDemo } from '../src/utils.js';

test('location matching checks block and division without case sensitivity', () => {
  const c = { block_address: '900 Block S Main', lmpd_division: '1st Division' };
  assert.equal(matchingLocation(c, 'MAIN'), true);
  assert.equal(matchingLocation(c, '1st'), true);
  assert.equal(matchingLocation(c, 'unknown'), false);
});

test('demo records remain visibly distinguishable', () => {
  const c = { offense: '[DEMO ONLY] Theft' };
  assert.equal(isDemo(c), true);
  assert.equal(offenseName(c), 'Theft');
});

test('category assignment supports a neutral color legend', () => {
  assert.equal(markerCategory('ROBBERY'), 'person');
  assert.equal(markerCategory('Theft'), 'property');
  assert.equal(markerCategory('Miscellaneous'), 'other');
});

test('coordinates reject null, non-numeric, or out of range', () => {
  assert.equal(validCoordinates(38.25, -85.75), true);
  assert.equal(validCoordinates(null, -85.75), false);
  assert.equal(validCoordinates('', -85.75), false);
  assert.equal(validCoordinates('north', -85.75), false);
  assert.equal(validCoordinates(120, -85.75), false);
});
