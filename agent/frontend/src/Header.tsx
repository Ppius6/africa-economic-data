import { AfricaIcon, MoonIcon, PlusIcon, SunIcon } from "./icons";

interface HeaderProps {
  hasConversation: boolean;
  onNewChat: () => void;
}

export function Header({ hasConversation, onNewChat }: HeaderProps) {
  return (
    <header>
      <button id="brand" className="pill" type="button" aria-label="Africa in Figures, start a new chat" onClick={onNewChat}>
        <AfricaIcon />
        Africa in Figures
      </button>
      <div id="actions">
        {hasConversation && (
          <button id="new-chat" className="pill" type="button" onClick={onNewChat}>
            <PlusIcon />
            New chat
          </button>
        )}
        <button
          id="theme"
          className="pill"
          type="button"
          aria-label="Switch between light and dark"
          title="Switch between light and dark"
          onClick={switchTheme}
        >
          {/* The styles show the one for the theme that a click switches to. */}
          <MoonIcon />
          <SunIcon />
        </button>
      </div>
    </header>
  );
}

function switchTheme() {
  const root = document.documentElement;
  // Until someone chooses a theme, the page follows the computer's setting.
  const isDark = root.dataset.theme
    ? root.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = isDark ? "light" : "dark";
  localStorage.setItem("theme", root.dataset.theme);
}
