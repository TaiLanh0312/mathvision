import test from 'node:test';
import assert from 'node:assert/strict';
import * as math from 'mathjs';
globalThis.window=globalThis;
globalThis.math=math;
await import('../local-math.js');
for (const [problem,expected] of [
 ['x^2-5x+6=0','x=3'],['x=x','\\mathbb{R}'],['x/x=1','setminus\\{0'],['x=x+1','Vô nghiệm'],
 ['(x^2-1)/(x-1)=2','Vô nghiệm'],['2x+1=7','x=3'],
 ['Giới hạn 1/x khi x -> 0','không tồn tại'],['lim 1/x x→0-','-\\infty'],
 ['lim 1/x^2 x→0','+\\infty'],['lim (x^2-1)/(x-1) x→1','\\(2\\)']
]) test(problem,()=>assert.ok(localMath(problem)?.answer.includes(expected)));
test('defer unknown input',()=>assert.equal(localMath('sin(x)=0'),null));
