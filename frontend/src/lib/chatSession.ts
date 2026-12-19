// A random id for the conversation in this tab. It only groups the conversation's
// messages in the backend's AI monitoring: it identifies nobody and grants nothing.
const STORAGE_KEY = "chat-session";

export function chatSessionId() {
  let id = sessionStorage.getItem(STORAGE_KEY);
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem(STORAGE_KEY, id);
  }
  return id;
}

/** The next message starts a new conversation. */
export function endChatSession() {
  sessionStorage.removeItem(STORAGE_KEY);
}
