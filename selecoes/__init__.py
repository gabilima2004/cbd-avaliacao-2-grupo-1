"""Caminhos explícitos de seleção, sem otimizador."""
from .core import HashComRID, TabelaSelecao
from .adaptadores import BMaisComRID, construir_indice_bmais

__all__ = ['HashComRID', 'TabelaSelecao', 'BMaisComRID', 'construir_indice_bmais']
