-- ====================================================================
-- FDE ENTERPRISE AGENT AUDIT LOG SCRIPT (Phase 4, Idempotent)
-- Purpose: Append-only audit table for LangGraph node & tool traces
-- Run as SQL Admin (sa) after scripts/setup_security_and_view.sql
-- ====================================================================

IF OBJECT_ID('FDE_VIEWS.AgentAuditLog', 'U') IS NULL
BEGIN
    CREATE TABLE FDE_VIEWS.AgentAuditLog (
        LogID INT IDENTITY(1,1) PRIMARY KEY,
        Timestamp DATETIME DEFAULT GETDATE(),
        SessionID VARCHAR(50),
        NodeExecuted VARCHAR(50),
        ToolName VARCHAR(100),
        Content NVARCHAR(MAX) -- NVARCHAR to safely handle JSON strings and large LLM outputs
    );
END
GO

-- Grant the agent user permission to write only (append-only) to this specific table
GRANT INSERT ON FDE_VIEWS.AgentAuditLog TO USR_FDE_RO;
DENY SELECT, UPDATE, DELETE ON FDE_VIEWS.AgentAuditLog TO USR_FDE_RO;
GO
