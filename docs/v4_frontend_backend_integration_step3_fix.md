# v4 Frontend Backend Integration Step3 Fix

Fixes the Step3 conversation-list 500 error by adding the missing service-layer methods:

- `ConversationService.list_conversations()`
- `ConversationService.get_conversation_view()`
- `GET /api/conversations/{conversation_id}/view`

Keep applying this as a minimal patch over `D:\Terminal\private-ai-terminal-current`.
