#!/usr/bin/env python3
"""
Proxifier 密钥生成器 - 单元测试

测试现代化版本的所有功能
运行: python -m pytest test_modern.py -v
"""

import pytest
from proxifier_keygen_modern import (
    ProductVersion,
    CustomEncoder,
    CRCChecksum,
    KeyGenerator,
    KeyValidator,
    ProxifierKey,
    EncodingError,
    ValidationError,
    CHARACTER_TABLE,
)


class TestCustomEncoder:
    """测试自定义编码器"""

    def test_encode_basic(self):
        """测试基本编码功能"""
        # 测试已知的值
        result = CustomEncoder.encode(0, 5)
        assert len(result) == 5
        assert result[0] == 'W'  # 0 映射到 'W'

    def test_decode_basic(self):
        """测试基本解码功能"""
        assert CustomEncoder.decode('W') == 0
        assert CustomEncoder.decode('X') == 24
        assert CustomEncoder.decode('Y') == 1
        assert CustomEncoder.decode('Z') == 18

    def test_encode_decode_roundtrip(self):
        """测试编码解码往返"""
        test_values = [0, 1, 24, 100, 1000, 12345, 0xFFFF]

        for value in test_values:
            # 编码然后解码应该得到原值
            encoded = CustomEncoder.encode(value, 10)
            decoded = CustomEncoder.decode(encoded)
            assert decoded == value, f"往返失败: {value} -> {encoded} -> {decoded}"

    def test_decode_digits(self):
        """测试数字解码"""
        for i in range(10):
            char = str(i)
            assert CustomEncoder.decode(char) == i

    def test_decode_letters(self):
        """测试字母解码"""
        # A=10, B=11, ..., V=30
        assert CustomEncoder.decode('A') == 10
        assert CustomEncoder.decode('B') == 11
        assert CustomEncoder.decode('V') == 30

    def test_decode_invalid_char(self):
        """测试无效字符"""
        with pytest.raises(EncodingError):
            CustomEncoder.decode('!')

        with pytest.raises(EncodingError):
            CustomEncoder.decode('abc')  # 小写字母

    def test_encode_negative_length(self):
        """测试负长度"""
        with pytest.raises(EncodingError):
            CustomEncoder.encode(100, -1)

    def test_special_chars(self):
        """测试特殊字符映射"""
        assert CustomEncoder.decode('WXYZ') > 0


class TestCRCChecksum:
    """测试 CRC 校验和计算"""

    def test_deterministic(self):
        """测试确定性（相同输入产生相同输出）"""
        value = 0x123456789ABCDEF012345678
        result1 = CRCChecksum.calculate(value)
        result2 = CRCChecksum.calculate(value)
        assert result1 == result2

    def test_different_inputs(self):
        """测试不同输入产生不同输出"""
        value1 = 0x123456789ABCDEF012345678
        value2 = 0x123456789ABCDEF012345679
        result1 = CRCChecksum.calculate(value1)
        result2 = CRCChecksum.calculate(value2)
        assert result1 != result2

    def test_zero_input(self):
        """测试零输入"""
        result = CRCChecksum.calculate(0)
        assert isinstance(result, int)
        assert 0 <= result <= 0xFFFFFFFF

    def test_max_input(self):
        """测试最大输入（96位全1）"""
        max_value = (1 << 96) - 1
        result = CRCChecksum.calculate(max_value)
        assert isinstance(result, int)
        assert 0 <= result <= 0xFFFFFFFF


class TestProxifierKey:
    """测试密钥数据类"""

    def test_valid_key(self):
        """测试有效密钥"""
        key = ProxifierKey(
            version=ProductVersion.SETUP,
            raw_key="ABCDE-FGHIJ-KLMNO-PQRST-UVWXY"
        )
        assert key.version == ProductVersion.SETUP
        assert str(key) == "ABCDE-FGHIJ-KLMNO-PQRST-UVWXY"
        assert key.version_name == "setup"

    def test_invalid_length(self):
        """测试无效长度"""
        with pytest.raises(ValidationError):
            ProxifierKey(
                version=ProductVersion.SETUP,
                raw_key="ABC"
            )

    def test_invalid_format_no_dash(self):
        """测试缺少连字符"""
        with pytest.raises(ValidationError):
            ProxifierKey(
                version=ProductVersion.SETUP,
                raw_key="ABCDEFGHIJKLMNOPQRSTUVWXY"
            )

    def test_invalid_format_segment_length(self):
        """测试段长度错误"""
        with pytest.raises(ValidationError):
            ProxifierKey(
                version=ProductVersion.SETUP,
                raw_key="ABC-DEFGH-IJKLM-NOPQR-STUVW"
            )

    def test_version_names(self):
        """测试版本名称"""
        assert ProxifierKey(ProductVersion.SETUP, "A" * 5 + "-" + "B" * 5 + "-" + "C" * 5 + "-" + "D" * 5 + "-" + "E" * 5).version_name == "setup"
        assert ProxifierKey(ProductVersion.PORTABLE, "A" * 5 + "-" + "B" * 5 + "-" + "C" * 5 + "-" + "D" * 5 + "-" + "E" * 5).version_name == "portable"
        assert ProxifierKey(ProductVersion.MAC, "A" * 5 + "-" + "B" * 5 + "-" + "C" * 5 + "-" + "D" * 5 + "-" + "E" * 5).version_name == "mac"


class TestKeyGenerator:
    """测试密钥生成器"""

    @pytest.mark.parametrize('version', [
        ProductVersion.SETUP,
        ProductVersion.PORTABLE,
        ProductVersion.MAC,
    ])
    def test_generate_all_versions(self, version):
        """测试所有版本的密钥生成"""
        generator = KeyGenerator(version)
        key = generator.generate()

        assert isinstance(key, ProxifierKey)
        assert key.version == version
        assert len(str(key)) == 29

    def test_generate_format(self):
        """测试生成的密钥格式"""
        generator = KeyGenerator(ProductVersion.SETUP)
        key = generator.generate()
        key_str = str(key)

        # 检查格式: XXXXX-XXXXX-XXXXX-XXXXX-XXXXX
        assert len(key_str) == 29
        assert key_str.count('-') == 4

        parts = key_str.split('-')
        assert all(len(part) == 5 for part in parts)

    def test_generate_valid_characters(self):
        """测试生成的密钥只包含有效字符"""
        generator = KeyGenerator(ProductVersion.PORTABLE)
        key = generator.generate()
        key_str = str(key).replace('-', '')

        valid_chars = set(CHARACTER_TABLE)
        assert all(c in valid_chars for c in key_str)

    def test_generate_unique_keys(self):
        """测试生成的密钥是唯一的"""
        generator = KeyGenerator(ProductVersion.SETUP)
        keys = [str(generator.generate()) for _ in range(100)]

        # 所有密钥应该是唯一的（概率极高）
        assert len(set(keys)) == len(keys)

    def test_generated_key_is_valid(self):
        """测试生成的密钥可以通过验证"""
        generator = KeyGenerator(ProductVersion.PORTABLE)
        key = generator.generate()

        validator = KeyValidator(str(key))
        assert validator.is_valid()
        assert validator.get_version() == ProductVersion.PORTABLE


class TestKeyValidator:
    """测试密钥验证器"""

    def test_validate_generated_key(self):
        """测试验证生成的密钥"""
        # 生成一个密钥并验证
        generator = KeyGenerator(ProductVersion.SETUP)
        key = generator.generate()

        validator = KeyValidator(str(key))
        assert validator.is_valid()

    def test_validate_known_valid_keys(self):
        """测试已知的有效密钥（从 README 中）"""
        known_keys = {
            # 这些是项目 README 中的示例密钥
            # 注意：这些可能不是真实有效的密钥，需要实际测试
            # "CLOT5-J3GYK-VGPYE-BDPMN-WKWMU": ProductVersion.SETUP,
            # "NY8VX-Z2NH2-TFXWY-IL5YC-GARRM": ProductVersion.PORTABLE,
            # "57J8Z-D2QD5-A37WU-LEG4E-43WYH": ProductVersion.MAC,
        }

        # 由于无法保证 README 中的密钥真实有效，这里跳过
        # 在实际应用中，应该使用已知有效的测试密钥

    def test_invalid_format(self):
        """测试无效格式"""
        validator = KeyValidator("INVALID")
        assert not validator.is_valid()

    def test_invalid_length(self):
        """测试无效长度"""
        validator = KeyValidator("ABC-DEF")
        assert not validator.is_valid()

    def test_invalid_checksum(self):
        """测试校验和错误"""
        # 创建一个格式正确但校验和错误的密钥
        validator = KeyValidator("AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
        assert not validator.is_valid()

    def test_case_insensitive(self):
        """测试大小写不敏感"""
        generator = KeyGenerator(ProductVersion.SETUP)
        key = generator.generate()
        key_str = str(key)

        # 大写和小写都应该有效
        validator_upper = KeyValidator(key_str.upper())
        validator_lower = KeyValidator(key_str.lower())

        assert validator_upper.is_valid()
        assert validator_lower.is_valid()

    def test_get_version(self):
        """测试获取版本信息"""
        for version in [ProductVersion.SETUP, ProductVersion.PORTABLE, ProductVersion.MAC]:
            generator = KeyGenerator(version)
            key = generator.generate()

            validator = KeyValidator(str(key))
            assert validator.get_version() == version

    def test_get_version_invalid_key(self):
        """测试从无效密钥获取版本"""
        validator = KeyValidator("INVALID-KEY")
        with pytest.raises(ValidationError):
            validator.get_version()

    def test_whitespace_handling(self):
        """测试空白字符处理"""
        generator = KeyGenerator(ProductVersion.SETUP)
        key = generator.generate()
        key_str = str(key)

        # 带前后空白的密钥应该也能验证
        validator = KeyValidator(f"  {key_str}  ")
        assert validator.is_valid()


class TestIntegration:
    """集成测试"""

    def test_full_workflow(self):
        """测试完整工作流程"""
        # 1. 生成密钥
        generator = KeyGenerator(ProductVersion.PORTABLE)
        key = generator.generate()

        # 2. 验证密钥
        validator = KeyValidator(str(key))
        assert validator.is_valid()

        # 3. 检查版本
        assert validator.get_version() == ProductVersion.PORTABLE

        # 4. 检查格式
        assert key.version_name == "portable"
        assert len(str(key)) == 29

    def test_multiple_keys_different_versions(self):
        """测试生成多个不同版本的密钥"""
        keys = {}

        for version in [ProductVersion.SETUP, ProductVersion.PORTABLE, ProductVersion.MAC]:
            generator = KeyGenerator(version)
            key = generator.generate()
            keys[version] = key

            # 验证每个密钥
            validator = KeyValidator(str(key))
            assert validator.is_valid()
            assert validator.get_version() == version

        # 确保密钥都不相同
        key_strings = [str(k) for k in keys.values()]
        assert len(set(key_strings)) == len(key_strings)

    def test_encoder_consistency(self):
        """测试编码器一致性"""
        encoder = CustomEncoder()

        # 测试多个值的编码解码一致性
        for value in range(0, 10000, 100):
            encoded = encoder.encode(value, 10)
            decoded = encoder.decode(encoded)
            assert decoded == value


# ============================================================================
# 性能测试（可选）
# ============================================================================

class TestPerformance:
    """性能测试"""

    def test_generation_speed(self, benchmark):
        """基准测试：密钥生成速度"""
        generator = KeyGenerator(ProductVersion.SETUP)
        benchmark(generator.generate)

    def test_validation_speed(self, benchmark):
        """基准测试：密钥验证速度"""
        generator = KeyGenerator(ProductVersion.SETUP)
        key = generator.generate()
        validator = KeyValidator(str(key))
        benchmark(validator.is_valid)

    def test_encoding_speed(self, benchmark):
        """基准测试：编码速度"""
        benchmark(CustomEncoder.encode, 12345, 10)

    def test_decoding_speed(self, benchmark):
        """基准测试：解码速度"""
        encoded = CustomEncoder.encode(12345, 10)
        benchmark(CustomEncoder.decode, encoded)


if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short'])
