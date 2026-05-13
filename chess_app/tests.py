import chess
from django.test import SimpleTestCase

from .ai_engine import get_ai_move


class AiEngineTests(SimpleTestCase):
    def test_get_ai_move_returns_legal_move(self):
        board = chess.Board()
        move_uci = get_ai_move(board.fen(), difficulty=3)

        self.assertIsNotNone(move_uci)
        self.assertIn(chess.Move.from_uci(move_uci), board.legal_moves)
