-- Extra autostart processes.

-- The herdr terminal, as Super + Return opens it. herdr starts its server with it and reopens
-- the Claude sessions (resume_agents_on_restore), so they're back without anyone at the desk.
-- Two seconds later than the desktop, like Omarchy's own extras.
o.exec_on_start("sleep 2 && omarchy-launch-terminal-herdr")
