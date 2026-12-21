# Madplan-skill

Lav ugens glutenfri madplan med Claude og [handle-mcp](https://github.com/NJohansen/handle-mcp), uden at vente på appen.

## Kom i gang (Claude Desktop eller Claude Code)

1. Installer [uv](https://docs.astral.sh/uv/).
2. Log ind hos nemlig.com: `uvx handle-mcp@latest login nemlig`
3. Tilføj serveren:
   - Claude Code: `claude mcp add handle -- uvx handle-mcp@latest`
   - Claude Desktop: se [handle-mcp setup](https://github.com/NJohansen/handle-mcp/blob/main/docs/setup.md).
4. Kopier `profile.example.json` til `profile.json` og ret navne, fødselsdato, ønsker og budget.
5. Gør skillen tilgængelig:
   - Claude Code: kopier mappen til `~/.claude/skills/madplan/`.
   - Claude Desktop/claude.ai: zip mappen og upload den under Indstillinger → Skills.
6. Skriv fx: *"Lav ugens madplan"* eller *"Hvad er på tilbud, som er glutenfrit?"*

Claude fylder kun kurven efter jeres ja. I betaler selv i butikken.

## Filer

- `SKILL.md`: reglerne Claude følger (gluten, kostråd, portioner, pakkestørrelser, budget, butik).
- `profile.example.json`: familiens profil. Felterne er de samme som backendens `Profile`, så appen kan bruge samme fil.
