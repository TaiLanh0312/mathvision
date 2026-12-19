import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const source = await readFile(new URL('../geokernel.js', import.meta.url), 'utf8');
const { solveProblem } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const distance = (a, b) => Math.hypot(...a.map((x, i) => x - b[i]));
const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-3, `${actual} != ${expected}`);

test('the symbol a is independent of a base side of 2a', () => {
  const result = solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh 2a, SA vuông góc đáy, SA = 2a.');
  assert.equal(result.ok, true);
  close(distance(result.spec.points.A, result.spec.points.B), 4.8);
  close(distance(result.spec.points.S, result.spec.points.A), 4.8);
  assert.equal(result.spec.entities.find(e => e.label === 'Thể tích').value, 'V = 8/3·a³');
});

test('explicit a=3 scales both the base and height', () => {
  const result = solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh 2a, SA vuông góc đáy, SA = 2a, a = 3.');
  assert.equal(result.ok, true);
  close(distance(result.spec.points.A, result.spec.points.B), 6);
  close(distance(result.spec.points.S, result.spec.points.A), 6);
  assert.equal(result.spec.entities.find(e => e.label === 'Thể tích').value, 'V = 72 (đvtt)');
});

test('literal dimensions remain literal', () => {
  const result = solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh 3, SA vuông góc đáy, SA = 4.');
  assert.equal(result.ok, true);
  close(distance(result.spec.points.A, result.spec.points.B), 3);
  close(distance(result.spec.points.S, result.spec.points.A), 4);
});

test('regular pyramid height uses the original unit a', () => {
  const result = solveProblem('Cho hình chóp đều S.ABCD cạnh đáy bằng 2a, chiều cao bằng 2a.');
  assert.equal(result.ok, true);
  close(result.spec.points.S[2], 4.8);
});

test('prism height uses the original unit a', () => {
  const result = solveProblem('Cho lăng trụ đứng tam giác đều cạnh đáy 2a, chiều cao bằng 3a.');
  assert.equal(result.ok, true);
  close(result.spec.points["A'"][2], 7.2);
});

test('an arbitrary tetrahedron is sent to the backend', () => {
  assert.equal(solveProblem('Cho tứ diện ABCD bất kỳ.').ok, false);
});

test('a regular tetrahedron still uses the local kernel', () => {
  const result = solveProblem('Cho tứ diện đều ABCD cạnh 2a.');
  assert.equal(result.ok, true);
  const { A, B, C, D } = result.spec.points;
  for (const edge of [[A, B], [A, C], [A, D], [B, C], [B, D], [C, D]]) close(distance(...edge), 4.8);
});

test('an unsupported section is not reported as completely handled', () => {
  const result = solveProblem('Cho hình chóp đều S.ABCD cạnh đáy bằng a, chiều cao bằng 2a. Mặt phẳng chứa CD vuông góc với mặt phẳng SAB, tính diện tích thiết diện.');
  assert.equal(result.ok, false);
});

test('a supported angle remains available offline', () => {
  const result = solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh a, SA vuông góc đáy, SA = a√2. Tính góc giữa SC và (ABCD).');
  assert.equal(result.ok, true);
  assert.ok(result.spec.layers.some(layer => layer.angles?.some(angle => angle.label === '45°')));
});

test('unsupported proofs are not replaced with a generic volume', () => {
  assert.equal(solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh a, SA vuông góc đáy, SA = 2a. Chứng minh SC vuông góc BD.').ok, false);
});

test('an assumed height is not used to answer a volume question', () => {
  assert.equal(solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh a, SA vuông góc đáy. Tính thể tích.').ok, false);
});

test('a schematic figure does not publish an invented volume', () => {
  const result = solveProblem('Cho hình chóp S.ABCD đáy vuông cạnh a, SA vuông góc đáy.');
  assert.equal(result.ok, true);
  assert.ok(result.spec.assumptions.length);
  assert.equal(result.spec.entities.some(entity => entity.label === 'Thể tích'), false);
});

test('contradictory regular pyramid dimensions are sent to the backend', () => {
  assert.equal(solveProblem('Cho hình chóp đều S.ABCD cạnh đáy bằng 2a, chiều cao bằng 2a, cạnh bên bằng a.').ok, false);
});
