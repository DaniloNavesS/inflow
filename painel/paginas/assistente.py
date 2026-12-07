"""Assistente em tela cheia: a mesma conversa do balão flutuante, com mais espaço."""
import streamlit as st

import chat

_, meio, _ = st.columns([1, 4, 1])
with meio:
    chat.conversa("pagina")
