"""Serializers for services."""

from rest_framework import serializers

from .models import Service


class ServiceSerializer(serializers.ModelSerializer):
    duration_minutes = serializers.IntegerField(min_value=1)
    price = serializers.DecimalField(max_digits=10, decimal_places=0, min_value=0)
    category_name = serializers.SerializerMethodField()

    def get_category_name(self, obj) -> str | None:
        return obj.category.name if obj.category is not None else None

    class Meta:
        model = Service
        fields = (
            "id",
            "business",
            "category",
            "category_name",
            "name",
            "description",
            "duration_minutes",
            "price",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "is_active", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance is not None:
            self.fields["business"].read_only = True
