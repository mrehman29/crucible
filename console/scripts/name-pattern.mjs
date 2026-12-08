// Single definition of the model-name / study-label pattern (mirrors the Python CI step).
export const MODEL_NAME_RE = /(?:qwen|gemma|mistral|quantduel|\bllama(?!(?:cpp|_cpp|\.cpp|-server)))/i;
