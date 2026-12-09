use std::collections::BTreeMap;
use zellij_tile::prelude::*;

#[derive(Default)]
struct State {
    sessions: Vec<(String, bool)>,
    cursor: usize,
    offset: usize,
    active_tab: bool,
    focused: bool,
    current: String,
    zellij_command: String,
}

register_plugin!(State);

impl State {
    fn refresh(&self) {
        run_command(
            &[
                &self.zellij_command,
                "list-sessions",
                "--short",
                "--no-formatting",
            ],
            BTreeMap::new(),
        );
        set_timeout(5.0);
    }

    fn select_names(&mut self, mut names: Vec<String>) {
        let selected = self.sessions.get(self.cursor).map(|s| s.0.clone());
        names.sort_by_key(|name| name.to_lowercase());
        names.dedup();
        self.sessions = names
            .into_iter()
            .map(|name| {
                let current = name == self.current;
                (name, current)
            })
            .collect();
        self.cursor = selected
            .and_then(|name| self.sessions.iter().position(|s| s.0 == name))
            .or_else(|| self.sessions.iter().position(|s| s.1))
            .unwrap_or(0);
    }

    fn switch(&self) {
        if let Some((name, current)) = self.sessions.get(self.cursor) {
            if *current {
                move_focus(Direction::Right);
            } else {
                switch_session(Some(name));
            }
        }
    }
}

impl ZellijPlugin for State {
    fn load(&mut self, config: BTreeMap<String, String>) {
        self.zellij_command = config
            .get("zellij_command")
            .cloned()
            .unwrap_or_else(|| "zellij".into());
        request_permission(&[
            PermissionType::ReadApplicationState,
            PermissionType::ChangeApplicationState,
            PermissionType::RunCommands,
        ]);
        subscribe(&[
            EventType::SessionUpdate,
            EventType::Key,
            EventType::Mouse,
            EventType::PermissionRequestResult,
            EventType::Timer,
            EventType::RunCommandResult,
        ]);
    }

    fn update(&mut self, event: Event) -> bool {
        match event {
            Event::PermissionRequestResult(PermissionStatus::Granted) | Event::Timer(_) => {
                self.refresh()
            }
            Event::RunCommandResult(Some(0), stdout, _, _) => {
                let names = String::from_utf8_lossy(&stdout)
                    .lines()
                    .filter(|line| !line.is_empty())
                    .map(String::from)
                    .collect();
                self.select_names(names);
            }
            Event::SessionUpdate(sessions, _) => {
                let plugin_id = get_plugin_ids().plugin_id;
                self.active_tab = false;
                self.focused = false;
                for session in &sessions {
                    if session.is_current_session {
                        self.current = session.name.clone();
                        for tab in &session.tabs {
                            if let Some(panes) = session.panes.panes.get(&tab.position) {
                                if let Some(pane) =
                                    panes.iter().find(|p| p.is_plugin && p.id == plugin_id)
                                {
                                    self.active_tab = tab.active;
                                    self.focused = pane.is_focused;
                                }
                            }
                        }
                    }
                }
                // On native Zellij, SessionUpdate may include only the current session.
                // The portable CLI supplies the complete list, including saved sessions.
                if self.sessions.is_empty() {
                    self.select_names(sessions.into_iter().map(|s| s.name).collect());
                } else {
                    for (name, current) in &mut self.sessions {
                        *current = *name == self.current;
                    }
                }
            }
            Event::Key(key) if key.has_no_modifiers() => match key.bare_key {
                BareKey::Up | BareKey::Char('k') => self.cursor = self.cursor.saturating_sub(1),
                BareKey::Down | BareKey::Char('j') => {
                    self.cursor = (self.cursor + 1).min(self.sessions.len().saturating_sub(1));
                }
                BareKey::Enter => self.switch(),
                BareKey::Esc => move_focus(Direction::Right),
                _ => return false,
            },
            Event::Mouse(Mouse::LeftClick(line, _)) if line >= 1 => {
                let index = self.offset + line as usize - 1;
                if index < self.sessions.len() {
                    self.cursor = index;
                    self.switch();
                }
            }
            Event::Mouse(Mouse::ScrollUp(_)) => self.cursor = self.cursor.saturating_sub(1),
            Event::Mouse(Mouse::ScrollDown(_)) => {
                self.cursor = (self.cursor + 1).min(self.sessions.len().saturating_sub(1));
            }
            _ => return false,
        }
        true
    }

    fn pipe(&mut self, message: PipeMessage) -> bool {
        // Every tab owns a sidebar; a broadcast must only focus the visible one.
        if message.name == "focus_sessions" && self.active_tab {
            focus_plugin_pane(get_plugin_ids().plugin_id, false, false);
            return true;
        }
        false
    }

    fn render(&mut self, rows: usize, cols: usize) {
        print_text_with_coordinates(Text::new(" Sessions").color_all(1), 0, 0, Some(cols), None);
        let available = rows.saturating_sub(3);
        if self.cursor < self.offset {
            self.offset = self.cursor;
        }
        if available > 0 && self.cursor >= self.offset + available {
            self.offset = self.cursor + 1 - available;
        }
        for (line, (name, current)) in self
            .sessions
            .iter()
            .skip(self.offset)
            .take(available)
            .enumerate()
        {
            let label: String = format!(" {} {}", if *current { "*" } else { " " }, name)
                .chars()
                .take(cols)
                .collect();
            let mut text = Text::new(label);
            if *current {
                text = text.color_all(2);
            }
            if self.focused && self.offset + line == self.cursor {
                text = text.selected();
            }
            print_text_with_coordinates(text, 0, line + 1, Some(cols), None);
        }
        if rows > 2 {
            print_text_with_coordinates(
                Text::new(" ^O e: sessions"),
                0,
                rows - 2,
                Some(cols),
                None,
            );
            print_text_with_coordinates(Text::new(" j/k Enter Esc"), 0, rows - 1, Some(cols), None);
        }
    }
}
