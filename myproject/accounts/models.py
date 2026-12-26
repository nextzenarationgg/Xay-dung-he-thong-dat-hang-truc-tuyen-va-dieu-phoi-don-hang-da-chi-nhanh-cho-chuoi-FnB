from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.
class User(AbstractUser):

    ROLE_CHOICES = [
        ('customer', 'Khách hàng'),
        ('branch_staff', 'Nhân viên chi nhánh'),
        ('delivery', 'Nhân viên giao hàng'),
        ('branch_admin', 'Quản trị chi nhánh'),
        ('super_admin', 'Quản trị tổng'),
    ]

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default='customer'
    )
    phone = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        unique=True,
    )

    def __str__(self):
        return self.username

class BranchMembership(models.Model):

    user = models.OneToOneField(
        'accounts.User',
        on_delete=models.CASCADE,
        related_name='branch_membership'
    )

    branch = models.ForeignKey(
        'branches.Branch',
        on_delete=models.PROTECT,
        related_name='members'
    )

    def __str__(self):
        return f'{self.user.username} - {self.branch.name}'


class EmployeeSalary(models.Model):
    """Mức lương cho nhân viên tại một chi nhánh.

    Anchored vào BranchMembership — mỗi nhân viên (User) có duy nhất 1 BranchMembership,
    và mỗi BranchMembership có một dòng EmployeeSalary.

    Lương được tính trừ từ doanh thu chi nhánh (revenue - salary = net profit).
    """
    branch_membership = models.OneToOneField(
        BranchMembership,
        on_delete=models.CASCADE,
        related_name='salary'
    )
    base_salary = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        help_text="Lương cơ bản hàng tháng (VND)"
    )
    allowance = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        blank=True,
        help_text="Phụ cấp tùy chọn (VND)"
    )
    deduction = models.DecimalField(
        max_digits=12,
        decimal_places=0,
        default=0,
        blank=True,
        help_text="Trừ tiền (VND)"
    )
    notes = models.TextField(
        blank=True,
        help_text="Ghi chú về thay đổi lương"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Lương {self.branch_membership.user.username} tại {self.branch_membership.branch.name}: {self.base_salary:,} VNĐ"

    @property
    def net_salary(self):
        """Lương ròng sau khi trừ và cộng."""
        return self.base_salary + self.allowance - self.deduction


class EmployeePayroll(models.Model):
    """Bảng lương tháng (historical records) - một dòng cho mỗi (branch, staff, period_month).

    Dùng để ghi nhận lương thực tế được trả cho từng nhân viên mỗi tháng.
    Khi 'chốt lương', sẽ copy từ EmployeeSalary (base_salary, allowance, deduction)
    sang đây + ghi nhận trạng thái.
    """
    class Status(models.TextChoices):
        PENDING = "pending", "Chờ duyệt"
        APPROVED = "approved", "Đã chốt"
        PAID = "paid", "Đã thanh toán"
        REJECTED = "rejected", "Từ chối"

    branch = models.ForeignKey(
        'branches.Branch',
        on_delete=models.PROTECT,
        related_name='payrolls'
    )
    staff = models.ForeignKey(
        'accounts.User',
        on_delete=models.PROTECT,
        related_name='payrolls'
    )
    period_month = models.DateField()  # Lưu ngày đầu tháng (YYYY-MM-01)

    # Lương tại thời điểm chốt (snapshot từ EmployeeSalary)
    base_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    allowance = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    deduction = models.DecimalField(max_digits=12, decimal_places=0, default=0)

    net_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)

    notes = models.TextField(blank=True, help_text="Ghi chú khi chốt/thanh toán")
    created_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_payrolls'
    )
    approved_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_payrolls'
    )
    paid_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='paid_payrolls'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('branch', 'staff', 'period_month')
        ordering = ('-period_month', 'staff__username')
        indexes = [
            models.Index(fields=['branch', 'period_month']),
            models.Index(fields=['staff', 'period_month']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"Lương {self.staff.username} - {self.period_month:%m/%Y} - {self.get_status_display()}"

    def save(self, *args, **kwargs):
        # Tự động tính net_salary
        self.net_salary = self.base_salary + self.allowance - self.deduction
        super().save(*args, **kwargs)