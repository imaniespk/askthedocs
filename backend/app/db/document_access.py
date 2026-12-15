"""Shared read policy. Bind the reader as $1 and alias documents as d."""

CAN_READ_DOCUMENT = """
    (d.user_id = $1 OR EXISTS (
        SELECT 1 FROM group_documents gd
        JOIN group_members gm ON gm.group_id = gd.group_id
        WHERE gd.document_id = d.id AND gm.user_id = $1
    ))
"""
