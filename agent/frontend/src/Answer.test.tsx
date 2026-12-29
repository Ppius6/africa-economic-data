import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { FormattedText } from "./Answer";

const html = (text: string) => renderToStaticMarkup(<FormattedText text={text} />);

test("shows paragraphs, bullets and bold text", () => {
  expect(html("**Spain** bought most.\n\n- one\n- **two**\n\nThe end.")).toBe(
    "<p><strong>Spain</strong> bought most.</p><ul><li>one</li><li><strong>two</strong></li></ul><p>The end.</p>",
  );
});

test("never turns the model's text into HTML", () => {
  expect(html("<img src=x onerror=alert(1)> **<b>bold</b>**")).toBe(
    "<p>&lt;img src=x onerror=alert(1)&gt; <strong>&lt;b&gt;bold&lt;/b&gt;</strong></p>",
  );
});
