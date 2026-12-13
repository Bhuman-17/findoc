import {useLayoutEffect, useRef} from 'react';

/** Scroll the message pane, never the surrounding workspace or page. */
export default function useChatScroll({messages, progress, contextKey, visible, pending}) {
  const ref = useRef(null);
  const following = useRef(true);
  const previousContext = useRef(contextKey);
  const previousMessages = useRef(messages);
  const onScroll = () => {
    const pane = ref.current;
    if (pane) following.current = pane.scrollHeight - pane.clientHeight - pane.scrollTop < 80;
  };
  useLayoutEffect(() => {
    if (previousContext.current !== contextKey ||
        (previousMessages.current !== messages && messages.at(-1)?.role === 'user')) {
      following.current = true;
    }
    previousContext.current = contextKey;
    previousMessages.current = messages;
    const pane = ref.current;
    if (visible && pane && following.current) pane.scrollTop = pane.scrollHeight;
  }, [messages, progress, contextKey, visible, pending]);
  return {ref, onScroll};
}
