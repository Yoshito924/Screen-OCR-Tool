import easyocr
import numpy as np
import re
from PIL import ImageGrab
import logging

# EasyOCRのログレベルを調整
logging.getLogger("easyocr.easyocr").setLevel(logging.ERROR)


class OCRProcessor:
    def __init__(self):
        try:
            # EasyOCRの初期化（GPU関連の警告を抑制）
            self.reader = easyocr.Reader(["ja", "en"], verbose=False)
        except Exception as e:
            print(f"OCRエンジンの初期化中にエラーが発生しました: {str(e)}")
            raise

    def capture_screen(self, x1, y1, x2, y2):
        """指定された範囲のスクリーンショットを取得"""
        return ImageGrab.grab(bbox=(x1, y1, x2, y2))

    def process_image(self, image):
        """画像からテキストを抽出"""
        img_np = np.array(image)
        return self.reader.readtext(img_np)

    def format_text(self, text_list):
        """OCRテキストのフォーマット処理"""
        # OCR結果のテキストのみを抽出
        texts = [result[1] for result in text_list]

        # 文字列を結合
        text = " ".join(texts)

        # 日本語文字の前後の空白を削除（URL・メールアドレスの直後は区切りとして残す）
        text = re.sub(r"([^\x01-\x7E]) ", r"\1", text)
        text = re.sub(r"([\x21-\x7E]*) (?=[^\x01-\x7E])", self._join_japanese, text)

        # 句読点の前の空白を削除（「.gitignore」のように後ろへ文字が続く記号は対象外）
        text = re.sub(r" +(?=[。．、！？]|[.,!?]+(?:\s|$))", "", text)

        # 日本語の文末で改行（3．14 のような全角の小数や、閉じ括弧の前では改行しない）
        text = re.sub(r"([。！？]+)(?![。！？」』）】\s]|$)", r"\1\n", text)
        text = re.sub(r"．(?![0-9A-Za-z０-９Ａ-Ｚａ-ｚ．」』）】\s]|$)", "．\n", text)

        # 改行は残し、連続する空白だけを1つにまとめる
        text = re.sub(r"[^\S\n]+", " ", text)
        text = re.sub(r" ?\n\s*", "\n", text)

        return text.strip()

    @staticmethod
    def _join_japanese(match):
        """日本語の前の空白を削除する。URL・メールアドレスは続けると壊れるため空白を残す"""
        token = match.group(1)
        return match.group(0) if "://" in token or "@" in token else token
