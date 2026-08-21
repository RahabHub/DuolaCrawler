"""
AES 解密工具。
Author: Rahab
"""

import base64

# PyCryptodome 沿用 Crypto 命名空间，并非已经停止维护的 PyCrypto。
from Crypto.Cipher import AES  # nosec B413
from Crypto.Util.Padding import unpad  # nosec B413

# AES-128-CBC, PKCS7 填充, 输出 Base64
_AES_KEY = b"IVIVIV_LUYILAFEI"
_AES_IV = b"XDXDXU_LUYILAFEI"


def decrypt_post_name(encrypted_b64: str) -> str:
    """解密帖子的标题/正文 (AES-128-CBC, Base64 编码)。"""
    ciphertext = base64.b64decode(encrypted_b64)
    cipher = AES.new(_AES_KEY, AES.MODE_CBC, iv=_AES_IV)
    plaintext = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plaintext.decode("utf-8")
