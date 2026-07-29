"""
AES 解密工具。密钥从小程序源码提取。
Author: Rahab
"""

import base64

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

# 自小程序 app-service.js 提取 (wx9ddd73d26fdbacba/463)
_AES_KEY = b"IVIVIV_LUYILAFEI"
_AES_IV = b"XDXDXU_LUYILAFEI"


def decrypt_post_name(encrypted_b64: str) -> str:
    """
    解密帖子的标题/正文。

    加密方案: AES-128-CBC, PKCS7 填充, 输出 Base64。
    密钥和 IV 硬编码在小程序客户端，所有用户共用。
    """
    ciphertext = base64.b64decode(encrypted_b64)
    cipher = AES.new(_AES_KEY, AES.MODE_CBC, iv=_AES_IV)
    plaintext = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plaintext.decode("utf-8")
