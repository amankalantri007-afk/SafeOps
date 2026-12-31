async function send(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("SafeOps is not responding. Is its window still open?");
  }
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(
      typeof detail === "string"
        ? sentence(detail)
        : `SafeOps could not do that (error ${response.status}).`,
    );
  }
  return response;
}

const sentence = (text) => `${text}.`.replace("..", ".");

const post = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const getAbout = async () => (await send("/api/about")).json();

export const getState = async () => (await send("/api/state")).json();

export const getFile = async (path) => (await (await send(`/api/files/${path}`)).json()).pieces;

export const getEmail = async (id) => (await (await send(`/api/emails/${id}`)).json()).pieces;

export const resetCompany = () => send("/api/reset", { method: "POST" });

export const getApprovals = async () => (await send("/api/approvals")).json();

export const decide = (id, approve, code) => send(`/api/approvals/${id}`, post({ approve, code }));

export const getAudit = async () => (await send("/api/audit")).json();

export const getSummary = async () => (await send("/api/summary")).json();

export const getEvaluation = async () => (await send("/api/evaluation")).json();

export const runEvaluation = async () => (await send("/api/evaluation", { method: "POST" })).json();

// The answer arrives as one line of JSON per step, while the agent is still working.
export async function runTask(request, onStep) {
  const response = await send("/api/run/live", post(request));
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  for (;;) {
    const { value, done } = await reader.read().catch(() => ({ done: true }));
    if (done) throw new Error("SafeOps stopped before the task was finished.");
    text += value;
    const lines = text.split("\n");
    text = lines.pop();
    for (const line of lines.map((item) => JSON.parse(item))) {
      if (line.step) onStep(line.step);
      if (line.error) throw new Error(sentence(line.error));
      if (line.result) return line.result;
    }
  }
}
