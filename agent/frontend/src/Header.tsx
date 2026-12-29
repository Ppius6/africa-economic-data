import { AfricaIcon, MoonIcon } from "./icons";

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
      <div className="pill">
        {hasConversation && <button id="new-chat" type="button" onClick={onNewChat}>New chat</button>}
        <button id="theme" type="button" aria-label="Switch between light and dark" onClick={switchTheme}>
          <MoonIcon />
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
