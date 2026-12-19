import { Capacitor, registerPlugin } from './vendor/capacitor-core.js';

window.ExamNative = registerPlugin('Exam');
window.MathVisionNative = Capacitor;
window.MathVisionScanner = registerPlugin('DocumentScanner');
