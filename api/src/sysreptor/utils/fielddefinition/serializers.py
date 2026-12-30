import datetime
from uuid import UUID

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from sysreptor.utils.fielddefinition.types import (
    BaseField,
    CweField,
    FieldDataType,
    FieldDefinition,
    ObjectField,
)
from sysreptor.utils.fielddefinition.validators import (
    BooleanValidatorWrapper,
    JsonSchemaValidator,
    JsonStringValidator,
    RegexPatternValidator,
)


@extend_schema_field(OpenApiTypes.OBJECT)
class DynamicObjectSerializer(serializers.Serializer):
    def __init__(self, *args, **kwargs):
        self._declared_fields = kwargs.pop('fields', {})
        super().__init__(*args, **kwargs)


class DateFieldSerializer(serializers.DateField):
    def to_internal_value(self, value):
        date = super().to_internal_value(value)
        if isinstance(date, datetime.date):
            return date.isoformat()
        else:
            return date


class CweFieldSerializer(serializers.CharField):
    def to_internal_value(self, data):
        out = super().to_internal_value(data)
        if not CweField.is_valid_cwe(out):
            raise serializers.ValidationError('Not a valid CWE')
        return out


class UserField(serializers.UUIDField):
    def to_internal_value(self, data):
        if not isinstance(data, str|UUID):
            self.fail('invalid', value=data)
        # Field data is stored as JSON
        return str(super().to_internal_value(data))


def serializer_from_definition(definition: FieldDefinition|ObjectField, validate_values=False, **kwargs):
    return DynamicObjectSerializer(
        fields={f.id: serializer_from_field(f, validate_values=validate_values) for f in definition.fields},
        **kwargs)


def serializer_from_field(definition: BaseField, validate_values=False, **kwargs):
    field_kwargs = kwargs | {
        'label': definition.label or definition.id,
        'required': False,
    }
    value_field_kwargs = field_kwargs | {
        'allow_null': True,
    }
    validators = []
    allow_blank = True

    if validate_values:
        field_kwargs |= {'validators': validators}
        value_field_kwargs |= {'validators': validators}

        if getattr(definition, 'required', False) and not field_kwargs.get('read_only'):
            field_kwargs |= {'required': True}
            value_field_kwargs |= {'required': True, 'allow_null': False}
            allow_blank = False
    if validate_values and (validator_fn := definition.extra_info.get('validate')):
        validators.append(BooleanValidatorWrapper(validator_fn))

    field_type = definition.type
    if field_type in [FieldDataType.STRING, FieldDataType.MARKDOWN, FieldDataType.CVSS, FieldDataType.COMBOBOX]:
        if validate_values and field_type == FieldDataType.STRING and definition.pattern:
            validators.append(RegexPatternValidator(definition.pattern))
        return serializers.CharField(trim_whitespace=False, allow_blank=allow_blank, **value_field_kwargs)
    elif field_type == FieldDataType.DATE:
        return DateFieldSerializer(**value_field_kwargs)
    elif field_type == FieldDataType.NUMBER:
        if validate_values:
            value_field_kwargs |= {
                'min_value': definition.minimum,
                'max_value': definition.maximum,
            }
        return serializers.FloatField(**value_field_kwargs)
    elif field_type == FieldDataType.BOOLEAN:
        return serializers.BooleanField(**value_field_kwargs)
    elif field_type == FieldDataType.ENUM:
        return serializers.ChoiceField(choices=[c.value for c in definition.choices], **value_field_kwargs)
    elif field_type == FieldDataType.CWE:
        return CweFieldSerializer(**value_field_kwargs)
    elif field_type == FieldDataType.USER:
        return UserField(**value_field_kwargs)
    elif field_type == FieldDataType.JSON:
        if validate_values:
            validators.append(JsonStringValidator())
            if definition.schema:
                validators.append(JsonSchemaValidator(schema=definition.schema or {}))
        return serializers.CharField(trim_whitespace=False, allow_blank=allow_blank, **value_field_kwargs)
    elif field_type == FieldDataType.OBJECT:
        return serializer_from_definition(definition, validate_values=validate_values, **field_kwargs)
    elif field_type == FieldDataType.LIST:
        return serializers.ListField(child=serializer_from_field(definition.items, validate_values=validate_values), allow_empty=allow_blank, **field_kwargs)
    else:
        raise ValueError(f'Encountered unsupported type in field definition: "{field_type}"')
