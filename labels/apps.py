from django.apps import AppConfig


class LabelsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'labels'
    verbose_name = 'Anti-counterfeit labels & certified images'

    def ready(self):
        from django.db.models.signals import post_save

        from labels import checks  # noqa: F401  (registers deployment checks)
        from labels.image_services import on_product_image_saved
        from marketplace.models import ProductImage

        post_save.connect(on_product_image_saved, sender=ProductImage, dispatch_uid='certify_product_image')
