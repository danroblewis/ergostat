/* A panel's visual elements (types.ts): measured from the drawn page (measure.ts, canvas.ts), predicted before drawing
   (predict.ts), their features for the eye models (features.ts). */
export * from "./types";
export * from "./features";
export { canvasMarks, recording, type CanvasMark } from "./canvas";
export { predictElements, predictPanel, CHAR_W, DIGIT_W, INK_H } from "./predict";
export { elementCharsOf, type ElementChars } from "./chars";
export { compareElements, TOLERANCE, type Match } from "./compare";
export { elementsOfPanel, elementsOfPage, onPage } from "./page";
