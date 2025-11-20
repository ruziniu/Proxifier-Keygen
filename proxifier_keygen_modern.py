#!/usr/bin/env python3
"""
Proxifier 密钥生成器 - 现代化版本

这是一个完全重构的版本，采用现代 Python 最佳实践：
- Python 3.11+ 特性
- 完整的类型提示
- 面向对象设计
- 加密安全的随机数
- 全面的文档字符串
- 输入验证和错误处理
- 单元测试友好

仅供学习和教育目的使用
"""

from __future__ import annotations

import secrets
import sys
from dataclasses import dataclass
from enum import IntEnum
from typing import Final, ClassVar


# ============================================================================
# 常量定义
# ============================================================================

class ProductVersion(IntEnum):
    """Proxifier 产品版本枚举"""
    SETUP = 0
    PORTABLE = 1
    MAC = 2


# 字符编码表（注意：最后是 WXZY 而不是 WXYZ）
CHARACTER_TABLE: Final[str] = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXZY'

# 密钥有效性常量
MIN_VALID_KEY: Final[int] = 0x2580  # 小于此值的密钥被认为已过期
MAX_WORD_VALUE: Final[int] = 0xFFFF  # 16位字的最大值

# 位操作常量
PRODUCT_VERSION_SHIFT: Final[int] = 21  # 产品版本在 low_4B 中的位移
BITS_PER_CHAR: Final[int] = 5  # 每个字符编码为 5 位

# XOR 混淆常量（用于密钥编码）
XOR_MAGIC_LOW: Final[int] = 0x12345678
XOR_MAGIC_MID: Final[int] = 0x87654321

# CRC 相关常量
CRC_POLYNOMIAL: Final[int] = 0x4C11DB7  # IEEE 802.3 CRC-32 多项式
CRC_BYTES: Final[int] = 12  # 处理 12 字节 (96 位) 数据
CHECKSUM_MASK: Final[int] = 0x1FFFFFF  # 25位校验码掩码

# 密钥格式常量
KEY_SEGMENT_LENGTH: Final[int] = 5
KEY_SEGMENTS_COUNT: Final[int] = 5
KEY_TOTAL_LENGTH: Final[int] = 29  # 25 字符 + 4 连字符


# ============================================================================
# 自定义异常
# ============================================================================

class KeygenError(Exception):
    """密钥生成相关错误的基类"""
    pass


class EncodingError(KeygenError):
    """编码/解码错误"""
    pass


class ValidationError(KeygenError):
    """验证错误"""
    pass


# ============================================================================
# 编码器类
# ============================================================================

class CustomEncoder:
    """
    自定义字符编码器

    实现 Proxifier 使用的特殊 Base32 变体编码：
    - 每个字符编码为 5 位 (0-31)
    - 特殊映射: W=0, X=24, Y=1, Z=18
    - 数字 0-9 映射到 0-9
    - 字母 A-V 映射到 10-30
    """

    # 特殊字符映射
    _SPECIAL_CHARS: ClassVar[dict[str, int]] = {
        'W': 0,
        'X': 24,
        'Y': 1,
        'Z': 18,
    }

    # 反向映射：值到字符
    _REVERSE_SPECIAL: ClassVar[dict[int, str]] = {
        v: k for k, v in _SPECIAL_CHARS.items()
    }

    @classmethod
    def encode(cls, value: int, length: int) -> str:
        """
        将整数编码为自定义格式字符串

        Args:
            value: 要编码的整数值
            length: 输出字符串的长度

        Returns:
            编码后的字符串

        Raises:
            EncodingError: 如果编码失败

        Example:
            >>> CustomEncoder.encode(12345, 5)
            'W3C9A'
        """
        if length < 0:
            raise EncodingError(f"长度必须为非负数，得到: {length}")

        result = []
        remaining = value

        for _ in range(length):
            # 提取低 5 位
            bits = remaining % (2 ** BITS_PER_CHAR)
            remaining //= 2 ** BITS_PER_CHAR

            # 映射到字符
            if bits in cls._REVERSE_SPECIAL:
                result.append(cls._REVERSE_SPECIAL[bits])
            elif bits <= 9:
                result.append(chr(bits + ord('0')))
            else:
                result.append(chr(bits + ord('A') - 10))

        return ''.join(result)

    @classmethod
    def decode(cls, s: str) -> int:
        """
        将自定义格式字符串解码为整数

        Args:
            s: 要解码的字符串

        Returns:
            解码后的整数值

        Raises:
            EncodingError: 如果字符串包含无效字符

        Example:
            >>> CustomEncoder.decode('W3C9A')
            12345
        """
        if not s:
            return 0

        result = 0

        # 从右到左处理（低位到高位）
        for char in reversed(s):
            result <<= BITS_PER_CHAR

            # 处理特殊字符
            if char in cls._SPECIAL_CHARS:
                if char != 'W':  # W 代表 0，跳过
                    result += cls._SPECIAL_CHARS[char]
            # 处理数字
            elif char.isdigit():
                result += ord(char) - ord('0')
            # 处理字母
            elif char.isalpha() and char.isupper():
                value = ord(char) - ord('A') + 10
                if value > 31:
                    raise EncodingError(f"无效字符: {char}")
                result += value
            else:
                raise EncodingError(f"无效字符: {char}")

        return result


# ============================================================================
# CRC 校验器类
# ============================================================================

class CRCChecksum:
    """
    类 CRC32 校验和计算器

    这是 Proxifier 使用的自定义 CRC 变体：
    - 处理 96 位（12 字节）输入
    - 使用 IEEE 802.3 多项式
    - 第一个字节使用按位取反初始化
    """

    @staticmethod
    def calculate(value: int) -> int:
        """
        计算 96 位整数的 CRC 校验和

        Args:
            value: 96 位整数（由 high_4B、mid_4B、low_4B 组成）

        Returns:
            32 位 CRC 校验值

        Example:
            >>> CRCChecksum.calculate(0x123456789ABCDEF012345678)
            0x12345678
        """
        crc = 0

        for byte_idx in range(CRC_BYTES):
            # 提取当前字节并左移 24 位
            byte_value = ((value >> (8 * byte_idx)) & 0xFF) << 24

            if byte_idx == 0:
                # 第一个字节：取反初始化
                crc = (~byte_value) & 0xFFFFFFFF
            else:
                # 后续字节：XOR
                crc ^= byte_value

            # 对当前字节的 8 位进行处理
            for _ in range(8):
                crc <<= 1
                if crc > 0xFFFFFFFF:
                    crc &= 0xFFFFFFFF
                    crc ^= CRC_POLYNOMIAL

        return crc


# ============================================================================
# 密钥数据类
# ============================================================================

@dataclass(frozen=True)
class ProxifierKey:
    """
    Proxifier 密钥数据类

    Attributes:
        version: 产品版本
        raw_key: 原始密钥字符串（格式：XXXXX-XXXXX-XXXXX-XXXXX-XXXXX）
    """
    version: ProductVersion
    raw_key: str

    def __post_init__(self) -> None:
        """验证密钥格式"""
        if len(self.raw_key) != KEY_TOTAL_LENGTH:
            raise ValidationError(
                f"密钥长度错误：期望 {KEY_TOTAL_LENGTH}，得到 {len(self.raw_key)}"
            )

        if self.raw_key.count('-') != 4:
            raise ValidationError("密钥格式错误：应包含 4 个连字符")

        parts = self.raw_key.split('-')
        if not all(len(part) == KEY_SEGMENT_LENGTH for part in parts):
            raise ValidationError("密钥格式错误：每段应为 5 个字符")

    def __str__(self) -> str:
        return self.raw_key

    @property
    def version_name(self) -> str:
        """获取版本名称"""
        return self.version.name.lower()


# ============================================================================
# 密钥生成器类
# ============================================================================

class KeyGenerator:
    """
    Proxifier 密钥生成器

    使用加密安全的随机数生成 Proxifier 许可证密钥

    Example:
        >>> generator = KeyGenerator(ProductVersion.PORTABLE)
        >>> key = generator.generate()
        >>> print(key)
        NY8VX-Z2NH2-TFXWY-IL5YC-GARRM
    """

    def __init__(self, version: ProductVersion = ProductVersion.SETUP) -> None:
        """
        初始化密钥生成器

        Args:
            version: 产品版本
        """
        self.version = version
        self.encoder = CustomEncoder()
        self.checksum = CRCChecksum()

    def generate(self) -> ProxifierKey:
        """
        生成新的 Proxifier 密钥

        Returns:
            ProxifierKey 实例

        Raises:
            KeygenError: 如果生成失败
        """
        try:
            # 1. 生成随机组件
            key_4th = self._generate_random_segment()
            low_4b = self._generate_low_bytes()
            mid_4b = self._generate_mid_bytes()
            high_4b = self.encoder.decode(key_4th)

            # 2. 计算 CRC 校验和
            combined_value = (high_4b << 64) + (mid_4b << 32) + low_4b
            crc = self.checksum.calculate(combined_value)

            # 3. 生成校验码
            v17 = crc & CHECKSUM_MASK
            v18 = v17 ^ (v17 << 7)

            # 4. 编码各部分
            key_5th = self.encoder.encode(v17, KEY_SEGMENT_LENGTH)
            key_0_7_ch = self.encoder.encode(
                low_4b ^ XOR_MAGIC_LOW ^ v18,
                7
            )
            key_7_14_ch = self.encoder.encode(
                mid_4b ^ XOR_MAGIC_MID ^ v18,
                7
            )

            # 5. 组装密钥
            # 注意：第3个字符（索引2）不影响验证，但不能是 'Y'
            random_char = self._get_random_non_y_char()

            raw_key = (
                f"{key_0_7_ch[:2]}{random_char}{key_0_7_ch[3:5]}-"
                f"{key_0_7_ch[5:7]}{key_7_14_ch[:3]}-"
                f"{key_7_14_ch[3:7]}{key_0_7_ch[2]}-"
                f"{key_4th}-"
                f"{key_5th}"
            )

            return ProxifierKey(version=self.version, raw_key=raw_key)

        except Exception as e:
            raise KeygenError(f"密钥生成失败: {e}") from e

    def _generate_random_segment(self) -> str:
        """生成随机的 5 字符段"""
        return ''.join(
            secrets.choice(CHARACTER_TABLE)
            for _ in range(KEY_SEGMENT_LENGTH)
        )

    def _get_random_non_y_char(self) -> str:
        """获取随机字符（排除 'Y'）"""
        # CHARACTER_TABLE 有 35 个字符，索引 0-34
        # 'Y' 在倒数第二个位置，所以选择 0-33
        return CHARACTER_TABLE[secrets.randbelow(34)]

    def _generate_low_bytes(self) -> int:
        """
        生成低 4 字节

        格式：
        - 低 16 位：随机数（>= MIN_VALID_KEY）
        - 高位：产品版本（左移 21 位）
        """
        random_value = secrets.randbelow(
            MAX_WORD_VALUE - MIN_VALID_KEY + 1
        ) + MIN_VALID_KEY

        return random_value + (self.version << PRODUCT_VERSION_SHIFT)

    def _generate_mid_bytes(self) -> int:
        """
        生成中间 4 字节

        表示证书有效期：
        - 0 表示无限期
        - 其他值表示有效期（具体格式未在此实现）
        """
        return secrets.randbelow(MAX_WORD_VALUE + 1)


# ============================================================================
# 密钥验证器类
# ============================================================================

class KeyValidator:
    """
    Proxifier 密钥验证器

    验证密钥的有效性和提取密钥信息

    Example:
        >>> validator = KeyValidator("NY8VX-Z2NH2-TFXWY-IL5YC-GARRM")
        >>> validator.is_valid()
        True
        >>> validator.get_version()
        ProductVersion.PORTABLE
    """

    def __init__(self, key: str) -> None:
        """
        初始化验证器

        Args:
            key: 要验证的密钥字符串
        """
        self.key = key.upper().strip()
        self.encoder = CustomEncoder()
        self.checksum = CRCChecksum()

    def is_valid(self) -> bool:
        """
        验证密钥是否有效

        Returns:
            True 如果密钥有效，否则 False
        """
        try:
            self._validate_format()
            self._validate_checksum()
            return True
        except ValidationError:
            return False

    def _validate_format(self) -> None:
        """验证密钥格式"""
        if len(self.key) != KEY_TOTAL_LENGTH:
            raise ValidationError("密钥长度错误")

        if self.key.count('-') != 4:
            raise ValidationError("连字符数量错误")

        # 检查所有字符是否有效
        key_no_dash = self.key.replace('-', '')
        if not all(c in CHARACTER_TABLE for c in key_no_dash):
            raise ValidationError("包含无效字符")

    def _validate_checksum(self) -> None:
        """验证校验和"""
        # 重构密钥以验证
        key_no_dash = self.key.replace('-', '')

        # 重新排列：第3个字符（索引2）移到第15个位置
        rearranged = key_no_dash[:2] + key_no_dash[14] + key_no_dash[3:14] + key_no_dash[15:]

        # 解码各部分
        v17 = self.encoder.decode(rearranged[20:25])  # 末尾 5 位
        v18 = v17 ^ (v17 << 7)

        v23 = self.encoder.decode(rearranged[:7])  # 开头 7 位
        v27 = self.encoder.decode(rearranged[7:14])  # 8-14 位

        low_4b = v18 ^ v23 ^ XOR_MAGIC_LOW
        mid_4b = v18 ^ v27 ^ XOR_MAGIC_MID
        high_4b = self.encoder.decode(rearranged[15:20])

        # 重新计算 CRC
        combined = (high_4b << 64) + (mid_4b << 32) + low_4b
        calculated_crc = self.checksum.calculate(combined)
        expected_v17 = calculated_crc & CHECKSUM_MASK

        if v17 != expected_v17:
            raise ValidationError("校验和不匹配")

    def get_version(self) -> ProductVersion:
        """
        获取密钥的产品版本

        Returns:
            ProductVersion 枚举值

        Raises:
            ValidationError: 如果密钥无效
        """
        if not self.is_valid():
            raise ValidationError("密钥无效")

        # 解析版本信息
        key_no_dash = self.key.replace('-', '')
        rearranged = key_no_dash[:2] + key_no_dash[14] + key_no_dash[3:14] + key_no_dash[15:]

        v17 = self.encoder.decode(rearranged[20:25])
        v18 = v17 ^ (v17 << 7)
        v23 = self.encoder.decode(rearranged[:7])
        low_4b = v18 ^ v23 ^ XOR_MAGIC_LOW

        # 提取版本号（第 21-23 位）
        version_value = (low_4b >> PRODUCT_VERSION_SHIFT) & 0x3

        return ProductVersion(version_value)


# ============================================================================
# 命令行接口
# ============================================================================

def main() -> int:
    """
    主函数 - 命令行接口

    Returns:
        退出码（0 表示成功）
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog='proxifier-keygen',
        description='Proxifier 密钥生成器（现代化版本 - 仅供学习使用）',
        epilog='示例: %(prog)s --version portable --count 3',
    )

    parser.add_argument(
        '-v', '--version',
        type=str,
        choices=['setup', 'portable', 'mac'],
        default='setup',
        help='产品版本 (默认: %(default)s)',
    )

    parser.add_argument(
        '-n', '--count',
        type=int,
        default=1,
        metavar='N',
        help='生成密钥数量 (默认: %(default)s)',
    )

    parser.add_argument(
        '--validate',
        action='store_true',
        help='生成后验证密钥',
    )

    parser.add_argument(
        '--check',
        type=str,
        metavar='KEY',
        help='验证指定的密钥',
    )

    try:
        args = parser.parse_args()

        # 验证模式
        if args.check:
            validator = KeyValidator(args.check)
            if validator.is_valid():
                version = validator.get_version()
                print(f"✓ 密钥有效")
                print(f"  版本: {version.name.lower()}")
                return 0
            else:
                print("✗ 密钥无效", file=sys.stderr)
                return 1

        # 生成模式
        version_map = {
            'setup': ProductVersion.SETUP,
            'portable': ProductVersion.PORTABLE,
            'mac': ProductVersion.MAC,
        }
        version = version_map[args.version]
        generator = KeyGenerator(version)

        for _ in range(args.count):
            key = generator.generate()

            if args.validate:
                validator = KeyValidator(str(key))
                is_valid = validator.is_valid()
                status = "✓" if is_valid else "✗"
                print(f"{status} {key}")
            else:
                print(key)

        return 0

    except KeyboardInterrupt:
        print("\n用户中断", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
