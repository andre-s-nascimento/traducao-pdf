(async function limparChatsGemini() {
  // === CONFIGURAÇÕES DE SEGURANÇA ===
  const MAX_EXCLUSOES = 20;      // Limite máximo de chats apagados por execução (evita bloqueios)
  const FILTRO_TITULO = "Tradução";      // Opcional: digite parte do título para apagar só chats específicos (ex: "Red Borg" ou "Tradução"). Deixe "" para apagar do topo para baixo.
  const PULAR_FIXADOS = true;    // Mantém chats fixados intactos
  const PAUSA_MS = 1200;         // Intervalo base entre cada exclusão (em milissegundos)

  const sleep = (ms) => new Promise(r => setTimeout(r, ms + Math.floor(Math.random() * 400)));
  let apagados = 0;

  console.log("🚀 Iniciando limpeza da barra lateral do Gemini...");

  while (apagados < MAX_EXCLUSOES) {
    // Localiza os itens de conversa visíveis na barra lateral
    const conversas = Array.from(document.querySelectorAll('a[href*="/app/"], [data-test-id="conversation"]'));
    let alvoEncontrado = false;

    for (const chat of conversas) {
      const container = chat.closest('li, [role="listitem"], .conversation-items-container') || chat.parentElement;
      if (!container) continue;

      const titulo = (chat.innerText || "").trim();

      // Verifica se está fixado (ícone de pin)
      if (PULAR_FIXADOS && container.querySelector('[data-mat-icon-name="push_pin"], [aria-label*="Desafixar"], [aria-label*="Unpin"]')) {
        continue;
      }

      // Aplica filtro de título, se configurado
      if (FILTRO_TITULO && !titulo.toLowerCase().includes(FILTRO_TITULO.toLowerCase())) {
        continue;
      }

      // Localiza o botão de opções (três pontinhos) do chat
      const btnOpcoes = container.querySelector('button[aria-label*="Mais"], button[aria-label*="More"], button[data-test-id="actions-menu-button"]');
      if (!btnOpcoes) continue;

      alvoEncontrado = true;
      console.log(`🗑️ [${apagados + 1}/${MAX_EXCLUSOES}] Apagando: "${titulo || 'Chat sem título'}"`);

      btnOpcoes.click();
      await sleep(500);

      // Procura a opção "Excluir" ou "Delete" no menu suspenso aberto
      const itensMenu = Array.from(document.querySelectorAll('[role="menuitem"], .mat-mdc-menu-item'));
      const btnExcluir = itensMenu.find(el => /excluir|delete/i.test(el.innerText));

      if (!btnExcluir) {
        console.warn("⚠️ Botão 'Excluir' não encontrado no menu. Fechando menu...");
        document.body.click();
        await sleep(500);
        continue;
      }

      btnExcluir.click();
      await sleep(600);

      // Confirma a exclusão no diálogo modal
      const botoesModal = Array.from(document.querySelectorAll('mat-dialog-container button, [role="dialog"] button'));
      const btnConfirmar = botoesModal.find(el => /^(excluir|delete|confirmar)$/i.test(el.innerText.trim()));

      if (btnConfirmar) {
        btnConfirmar.click();
        apagados++;
        await sleep(PAUSA_MS);
        break; // Reinicia o loop para ler o DOM atualizado
      } else {
        console.warn("⚠️ Botão de confirmação não encontrado. Abortando por segurança.");
        return;
      }
    }

    if (!alvoEncontrado) {
      console.log("🏁 Nenhum outro chat correspondente visível na lista.");
      break;
    }
  }

  console.log(`✅ Concluído! Total de conversas excluídas: ${apagados}.`);
})();