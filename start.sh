#!/bin/sh
# Render-compatible startup script
# NOTE: never run `n8n user-management:reset` here — it clears the owner
# email/password on every boot and would lock the owner out after any restart.
exec n8n start
