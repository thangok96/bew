var swatch_size = 0;
if ($('.btn-compare').length) {
	var Hogwarts = {
		init: function(){
			this.ComparePD.init();
		}
	}
	$(window).load(function(){
		Hogwarts.init();
		var select_id_1 = "";
		var select_url_1 = "";
		var select_image_1 = "";
		var select_title_1 = "";
		var select_id_2 = "";
		var select_url_2 = "";
		var select_image_2 = "";
		var select_title_2 = "";
		$("#select_list_chonxe_1").on('change', function(){
			select_id_1 = $(this).find(':selected').data('id');
			select_url_1 = $(this).find(':selected').data('url');
			select_image_1 = $(this).find(':selected').data('image');
			select_title_1 = $(this).find(':selected').data('title');	
		})
		$("#select_list_chonxe_2").on('change', function(){
			select_id_2 = $(this).find(':selected').data('id');
			select_url_2 = $(this).find(':selected').data('url');
			select_image_2 = $(this).find(':selected').data('image');
			select_title_2 = $(this).find(':selected').data('title');	
		})
		$("#load_info_product").click(function(){
			$('#compareProduct .listCpPd .compareItem').each(function(){
				var remove = $(this).data("id");	
				Hogwarts.ComparePD.removeItemCompare(remove);	 
			})
			$('#compareProduct').fadeIn(500);
			Hogwarts.ComparePD.addItemCompare(select_id_1,select_url_1,select_image_1,select_title_1);
			Hogwarts.ComparePD.addItemCompare(select_id_2,select_url_2,select_image_2,select_title_2);
			setTimeout(function(){ 
				location.reload();
			}, 500);
		})
	})
	Hogwarts.ComparePD = {
		init: function(){
			$(document).on('click','.pdCompare a', this.toggleItemCompare);
			$(document).on('click','.btn-compare', this.toggleItemCompare);
			$(document).on('click','.mainCpPd .toggleButton a', this.toggleSlideCompare );
			$(document).on('click','.removeCPItem', function(){
				Hogwarts.ComparePD.removeItemCompare($(this).data('item'))
			});
			this.getDefaulItem();
		},
		toggleItemCompare: function(){
			$(this).toggleClass('checked');
			var id = $(this).data('id'),
					url = $(this).data('url'),
					image = $(this).data('image'),
					title = $(this).data('title');
			$('#compareProduct').fadeIn(500);
			Hogwarts.ComparePD.checkAddCompareList(id,url,image,title);
		},
		toggleSlideCompare: function(){
			$('#compareProduct .mainCpPd').toggleClass('toggleSlide');
		},
		checkAddCompareList: function(id,url,image,title){
			var sizeCheck = $('#compareProduct .listCpPd .compareItem[data-id="'+id+'"]').length;
			if( sizeCheck > 0 ){
				Hogwarts.ComparePD.removeItemCompare(id);
			}else{
				Hogwarts.ComparePD.addItemCompare(id,url,image,title);
				$('#compareProduct .mainCpPd').addClass('toggleSlide');
			}
		},
		removeItemCompare: function(id){
			$('#compareProduct .listCpPd .compareItem[data-id="'+id+'"]').remove();
			$('.pdCompare a[data-id="'+id+'"]').removeClass('checked');
			$('.btn-compare[data-id="'+id+'"]').removeClass('checked');
			$.removeCookie(id, { path: '/' });
			var $item = $('#compareProduct .listCpPd .compareItem');
			Hogwarts.ComparePD.checkShowCompareBox($item);
		},
		checkShowCompareBox: function($item){
			var number = $item.length;
			switch(number) {
				case 0:
					$('#compareProduct').hide();
					$('#compareProduct .mainCpPd .linkToCompare').hide();
					$('#compareProduct .mainCpPd').removeClass('toggleSlide');
					$('.compare-counter').text(number);
					break;
				case 1:
					$('#compareProduct').fadeIn(500);
					//$('#compareProduct .mainCpPd').addClass('toggleSlide');
					$('#compareProduct .mainCpPd .linkToCompare').fadeOut(500);
					$('.compare-counter').text(number);
					break;
				case 2:
					$('#compareProduct').fadeIn(500);
					//$('#compareProduct .mainCpPd').addClass('toggleSlide');
					$('#compareProduct .mainCpPd .linkToCompare').fadeIn(500);
					$('.compare-counter').text(number);
					break;
				default:

			}
		},
		addItemCompare: function(id,url,image,title){
			var $compare = $('#compareProduct'),
					$wrapcompare = $compare.find('.listCpPd'),
					itemCompare = '';
			itemCompare += '<div class="compareItem" data-id="'+id+'">';
			itemCompare += '<div class="siteItem clearfix">';

			itemCompare += '<div class="imageItem">';
			itemCompare += '<a href="'+url+'"><img src="'+image+'" /></a>';
			itemCompare += '</div>';
			itemCompare += '<div class="detailItem">';
			itemCompare += '<a href="'+url+'">'+title+'</a>';
			itemCompare += '<a class="removeCPItem" href="javascript:void(0)" data-item="'+id+'">Xóa sản phẩm</a>';
			itemCompare += '</div>';

			itemCompare += '</div>';
			itemCompare += '</div>';
			if($wrapcompare.children().length < 2 ){
				console.log("append");
				$wrapcompare.append(itemCompare);
			}else{
				var idRemove = $wrapcompare.find('.compareItem:eq(-1)').data('id');

				console.log("remove");
				Hogwarts.ComparePD.removeItemCompare(idRemove);
				$wrapcompare.append(itemCompare);
			}
			$.cookie(id, url , { expires: 1, path: '/' });
			var $item = $('#compareProduct .listCpPd .compareItem');
			Hogwarts.ComparePD.checkShowCompareBox($item);
		},
		getDefaulItem: function(){
			$.each($.cookie(), function(i, v) {
				//console.log($.cookie());

				var itemURL = v,
						itemID = '';
				if(itemURL.indexOf('product') > 0 ){
					itemID = i;
					$('.btn-compare[data-id="'+itemID+'"]').addClass('checked')
					$('.pdCompare a[data-id="'+itemID+'"]').addClass('checked')
					$.ajax({
						url: itemURL + '.js',
						async: false,
						success: function (product) {
							var id = product.id,
									url = product.url,
									image = Haravan.resizeImage(product.featured_image,'small'),
									title = product.title;
							Hogwarts.ComparePD.addItemCompare(id,url,image,title);
						}
					})
				}
			});
		}
	};
} 
$(document).ready(function() {
	$(function() {
		$(".js-qty__num").keypress(function(event) {
			if (event.which != 8 && event.which != 0 && (event.which < 48 || event.which > 57)) {
				return false;
			}
		});
	});
	if($(window).width()> 768){
		setTimeout(function() {
			$("#ProductThumbs .thumbnail-item:first-child a").trigger('click');
		},100);
	};
});

window.pianomienbac = { 
	init: function(){
		this.global();
		this.slider_orther();
		this.footerscript();
		this.loadvideo();
		switch (window.shop.template) {
			case 'index':
				this.index();
				this.homevideo();
				break;
			case 'product':
				this.product();
				this.callFirstVariant();
				this.seenproduct();
				break;
			case 'collection':
				this.collection();
				break;
		} 
	},
	global: () =>{
		initCartHeader();
		$('[data-fancybox]').fancybox();
		$(".load-ajax").click(function(){
			var _this = $(this);
			var _url = $(this).data('url');
			var _container = $(this).data('container');
			$(_container).append('<div class="loading-ajax-once-time">Đang cập nhật dữ liêu...</div>')
			$.ajax({
				url: _url,
				async : false,
				type:'GET',
				success:function(data){
					$(_container).remove('.loading-ajax-once-time');
					$(_container).html(data);
					_this.removeClass('load-ajax');
				},
				complete:function() {
				}
			});
		});
		$(document).on('click','.desktop-cart-wrapper .quickview-cart ul li .cart__remove',  function(e){
			e.preventDefault() ;
			var params = {
				type: 'POST',
				url: '/cart/change.js',
				data: $(this).attr('href').split('?')[1],
				async : false,
				success: function() {
					$.ajax({
						type: 'GET',
						url: '/cart?view=desktopheader',
						async: true,
						success: function(data){
							updateCart();
							$('.desktop-cart-wrapper .quickview-cart').html(data);
							initCartHeader();
						}
					})
				},
				error: function(XMLHttpRequest, textStatus) {
					Haravan.onError(XMLHttpRequest, textStatus);
				}
			};
			jQuery.ajax(params);	
		})
		$(document).on('click','.desktop-cart-wrapper1 .quickview-cart ul li .cart__remove',  function(e){
			e.preventDefault() ;
			var params = {
				type: 'POST',
				url: '/cart/change.js',
				data: $(this).attr('href').split('?')[1],
				async : false,
				success: function() {
					$.ajax({
						type: 'GET',
						url: '/cart?view=desktopheader',
						async: true,
						success: function(data){
							updateCart();
							$('.desktop-cart-wrapper1 .quickview-cart').html(data);
							initCartHeader();
						}
					})
				},
				error: function(XMLHttpRequest, textStatus) {
					Haravan.onError(XMLHttpRequest, textStatus);
				}
			};
			jQuery.ajax(params);	
		})
		$(document).on("click",".buy-now", function(e){
			e.preventDefault() ;
			var params = {
				type: 'POST',
				url: '/cart/add.js',
				async : false,
				data: {quantity:1,id:$(this).data('id')},
				dataType: 'json',
				success: function(line_item) {
					window.location = '/checkout';
				},
				error: function(XMLHttpRequest, textStatus) {
					Haravan.onError(XMLHttpRequest, textStatus);
				}
			};
			jQuery.ajax(params);
		});
		$(document).on("click",".buy-now2", function(e){
			e.preventDefault() ;
			var params = {
				type: 'POST',
				url: '/cart/add.js',
				async : false,
				data: {quantity:1,id:$(this).data('id')},
				dataType: 'json',
				success: function(line_item) {
					window.location = '/cart';
				},
				error: function(XMLHttpRequest, textStatus) {
					alert("Sản phẩm này bạn đặt tạm thời vượt quá tồn kho !");
				}
			};
			jQuery.ajax(params);
		});
		$(document).on("click",".add-to-cart", function(e){
			e.preventDefault() ;
			var params = {
				type: 'POST',
				url: '/cart/add.js',
				async : false,
				data: {quantity:1,id:$(this).data('id')},
				dataType: 'json',
				success: function(line_item) {
					updateCart();
					updateCartModal();
					/*jQuery('html, body').animate({
				scrollTop: 0
			}, 500);*/
				},
				error: function(XMLHttpRequest, textStatus) {
					Haravan.onError(XMLHttpRequest, textStatus);
				}
			};
			jQuery.ajax(params);
		});
		$('#buy-now').click(function(e){	
			e.preventDefault() ;
			var qty = $('#Quantity').val();
			var params = {
				type: 'POST',
				url: '/cart/add.js',
				async : false,
				data: {quantity:qty,id:$('#productSelect').val()},
				dataType: 'json',
				success: function(line_item) {
					window.location = '/checkout';
				},
				error: function(XMLHttpRequest, textStatus) {
					Haravan.onError(XMLHttpRequest, textStatus);
				}
			};
			jQuery.ajax(params);
		});
	},
	index: () =>{
		var sync1 = $("#sync1"),
				sync2 = $("#sync2"),
				slidesPerPage = 4,
				syncedSecondary = !0;

		function syncPosition(e) {
			var a = e.item.count - 1,
					s = Math.round(e.item.index - e.item.count / 2 - .5);
			s < 0 && (s = a), s > a && (s = 0), sync2.find(".owl-item").removeClass("current").eq(s).addClass("current");
			var n = sync2.find(".owl-item.active").length - 1,
					i = sync2.find(".owl-item.active").first().index();
			s > sync2.find(".owl-item.active").last().index() && sync2.data("owl.carousel").to(s, 100, !0), s < i && sync2.data("owl.carousel").to(s - n, 100, !0)
		}

		function syncPosition2(e) {
			if (syncedSecondary) {
				var a = e.item.index;
				sync1.data("owl.carousel").to(a, 1000, !0)
			}
		}
		sync1.owlCarousel({
			items: 1,
			smartSpeed: 1000,
			autoHeight: true,
			nav: !0,
			autoplay: !0,
			autoplayHoverPause: !0,
			dots: !1,
			loop: !0,
			responsiveRefreshRate: 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>']
		}).on("changed.owl.carousel", syncPosition), sync2.on("initialized.owl.carousel", function() {
			sync2.find(".owl-item").eq(0).addClass("current")
		}).owlCarousel({
			items: slidesPerPage,
			responsive: {
				0: {
					items: 2
				},
				480: {
					items: 2
				},
				768: {
					items: 4
				},
				1000: {
					items: 5
				}
			},
			dots: !1,
			nav: !1,
			smartSpeed: 1000,
			slideBy: slidesPerPage,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsiveRefreshRate: 200
		}).on("changed.owl.carousel", syncPosition2), sync2.on("click", ".owl-item", function(e) {
			e.preventDefault();
			var a = $(this).index();
			sync1.data("owl.carousel").to(a, 1000, !0)
		});	
	},
	homevideo: () =>{
		$(".playclickyt").each(function() {
			$(document).delegate('#'+this.id, 'click', function() {
				// Create an iFrame with autoplay set to true
				var iframe_url = "https://www.youtube.com/embed/" + this.id + "?autoplay=0&autohide=1";
				if ($(this).data('params')) iframe_url+='&'+$(this).data('params');
				var vheight = $('.video-big').height();
				// The height and width of the iFrame should be the same as parent
				var iframe = $('<iframe/>', {'frameborder': '0', 'src': iframe_url, 'width': ($('.youtube').width()-1), 'height': vheight })
				// Replace the YouTube thumbnail with YouTube HTML5 Player
				$('.hv-video').html(iframe)
				$('.hv-video').children().wrap("<div class='video-wrapper'></div>");
				$('.youtube-detail').hide();
				$('.video-list div.item').removeClass('active');
				$('#'+this.id).addClass('active');
				let title = $(this).find('.title').text();
				let price = $(this).find('.price').text();
				let pro_id = $(this).data('product-id');
				let pro_url = $(this).data('url');
				$('.hv-info__title > a').text(title);
				$('.hv-info__title > a, .hv-detail-btn').attr('href', pro_url);
				$('.hv-info__price').html(price);
				$('.hv-info__action > .buy-now2').attr('data-id', pro_id);
			});
		});
		var tag = document.createElement('script');
		tag.src = 'https://www.youtube.com/player_api';
		var firstScriptTag = document.getElementsByTagName('script')[0];
		firstScriptTag.parentNode.insertBefore(tag, firstScriptTag);
		var tv,playerDefaults = {
			autoplay: 0,
			autohide: 1,
			modestbranding: 0,
			rel: 0,
			showinfo: 0,
			controls: 0,
			disablekb: 1,
			enablejsapi: 0,
			iv_load_policy: 3
		};
		var vid = [{
			'videoId': '6MtH-HxAG-I',
			'startSeconds': 5,
			'endSeconds': 36,
			'suggestedQuality': 'hd720'
		}], randomvid = Math.floor(Math.random() * (vid.length - 1 + 1));
		function onYouTubePlayerAPIReady() {
			tv = new YT.Player('tv', {
				events: {
					'onReady': onPlayerReady,
					'onStateChange': onPlayerStateChange
				},
				playerVars: playerDefaults
			});
		}
		function onPlayerReady() {
			tv.mute();
			tv.loadVideoById(vid[randomvid]);
		}
		function onPlayerStateChange(e) {
			if (e.data === 1) {
				$('#tv').addClass('active');
			}
			else if (e.data === 0) {
				tv.seekTo(vid[randomvid].startSeconds)
			}
		}
	},
	collection: () =>{},
	callFirstVariant: () =>{

		var swatch_size = parseInt($('.select-swatch').children().size());
		var _chage = '';
		$('.swatch-element[data-value="'+$('.selector-wrapper .single-option-selector').eq(0).val()+'"]').find('input').click();
		$('.swatch-element[data-value="'+$('.selector-wrapper .single-option-selector').eq(1).val()+'"]').find('input').click();

		if(swatch_size == 2){
			var _avi_op1 = '';
			var _avi_op2 = '';
			var _count = $('#variant-swatch-1 .swatch-element').size();
			$('#variant-swatch-0 .swatch-element').each(function(ind,value){
				var _key = $(this).data('value');
				var _unavi = 0;
				$('.single-option-selector').eq(0).val(_key).change();
				$('#variant-swatch-1 .swatch-element').each(function(i,v){
					var _val = $(this).data('value');
					$('.single-option-selector').eq(1).val(_val).change();
					if(check_variant == true){
						if(_avi_op1 == ''){
							_avi_op1 = _key;
						}
						if(_avi_op2 == ''){
							_avi_op2 = _val;
						}
					}else{
						_unavi += 1;
					}
				})
				if(_unavi == _count){
					$('#variant-swatch-0 .swatch-element[data-value = "'+_key+'"]').addClass('soldout');
					$('#variant-swatch-0 .swatch-element[data-value = "'+_key+'"]').find('input').attr('disabled','disabled');	
				}
			})
			$('#variant-swatch-1 .swatch-element[data-value = "'+_avi_op2+'"] input').click();
			$('#variant-swatch-0 .swatch-element[data-value = "'+_avi_op1+'"] input').click();
		}else if(swatch_size == 3){
			var _avi_op1 = '';
			var _avi_op2 = '';
			var _avi_op3 = '';
			var _size_op2 = $('#variant-swatch-1 .swatch-element').size();
			var _size_op3 = $('#variant-swatch-2 .swatch-element').size();

			$('#variant-swatch-0 .swatch-element').each(function(ind,value){
				var _key_va1 = $(this).data('value');
				var _count_unavi = 0;
				$('.single-option-selector').eq(0).val(_key_va1).change();
				$('#variant-swatch-1 .swatch-element').each(function(i,v){
					var _key_va2 = $(this).data('value');
					var _unavi_2 = 0;
					$('.single-option-selector').eq(1).val(_key_va2).change();
					$('#variant-swatch-2 .swatch-element').each(function(j,z){
						var _key_va3 = $(this).data('value');
						$('.single-option-selector').eq(2).val(_key_va3).change();
						if(check_variant == true){
							if(_avi_op1 == ''){
								_avi_op1 = _key_va1;
							}
							if(_avi_op2 == ''){
								_avi_op2 = _key_va2;
							}
							if(_avi_op3 == ''){
								_avi_op3 = _key_va3;
							}
						}else{
							_unavi_2 += 1;
						}
					})
					if(_unavi_2 == _size_op3){
						_count_unavi += 1;
					}
				})
				if(_size_op2 == _count_unavi){
					$('#variant-swatch-0 .swatch-element[data-value = "'+_key_va1+'"]').addClass('soldout');
					$('#variant-swatch-0 .swatch-element[data-value = "'+_key_va1+'"]').find('input').attr('disabled','disabled');
				}
			})
			$('#variant-swatch-0 .swatch-element[data-value = "'+_avi_op1+'"] input').click();
		}
		var img_ = $('#variant-swatch-0 .swatch-element[data-value = "'+_avi_op1+'"] input').data('img-src');

	},
	product: () =>{
		jQuery('#PageContainer').on('click','.input-product', function(e) {  
			//đếm số lượng swatch đang có
			swatch_size = parseInt($('#product-select-watch').children().size());
			//đặt biến input vừa chọn và $this
			var $this = $(this);
			//đặt biến _available 
			var _available = '';
			//loại bỏ tất cả class sd ở các label khác nếu có
			$this.parent().siblings().find('label').removeClass('sd');
			//thêm class sd vào input vừa chọn
			$this.next().addClass('sd');
			//đặt biến name = thuộc tính name option1 nếu swatch_size = 1 / option2 / option3 
			var name = $this.attr('name');
			//đặt biến value = value của input đang chọn và chuyển select ẩn về giá trị tương ứng
			var value = $this.val();
			$('select[data-option='+name+']').val(value).trigger('change');

			if(swatch_size == 2){
				if(name.indexOf('1') != -1){

					$('#variant-swatch-1 .swatch-element').find('input').prop('disabled', false);
					$('#variant-swatch-2 .swatch-element').find('input').prop('disabled', false);
					$('#variant-swatch-1 .swatch-element label').removeClass('sd');
					$('#variant-swatch-1 .swatch-element').removeClass('soldout');
					$('.selector-wrapper .single-option-selector').eq(1).find('option').each(function(){
						var _tam = $(this).val();
						$(this).parent().val(_tam).trigger('change');
						if(check_variant){
							if(_available == '' ){
								_available = _tam;
							}
						}else{
							$('#variant-swatch-1 .swatch-element[data-value="'+_tam+'"]').addClass('soldout');
							$('#variant-swatch-1 .swatch-element[data-value="'+_tam+'"]').find('input').prop('disabled', true);
						}
					})
					$('.selector-wrapper .single-option-selector').eq(1).val(_available).trigger('change');
					$('#variant-swatch-1 .swatch-element[data-value="'+_available+'"] label').addClass('sd');
					console.log(_available);
				}
			}
			else if (swatch_size == 3){
				var _count_op2 = $('#variant-swatch-1 .swatch-element').size();
				var _count_op3 = $('#variant-swatch-2 .swatch-element').size();
				if(name.indexOf('1') != -1){
					$('#variant-swatch-1 .swatch-element').find('input').prop('disabled', false);
					$('#variant-swatch-2 .swatch-element').find('input').prop('disabled', false);
					$('#variant-swatch-1 .swatch-element label').removeClass('sd');
					$('#variant-swatch-1 .swatch-element').removeClass('soldout');
					$('#variant-swatch-2 .swatch-element label').removeClass('sd');
					$('#variant-swatch-2 .swatch-element').removeClass('soldout');
					var _avi_op1 = '';
					var _avi_op2 = '';
					$('#variant-swatch-1 .swatch-element').each(function(ind,value){
						var _key = $(this).data('value');
						var _unavi = 0;
						$('.single-option-selector').eq(1).val(_key).change();
						$('#variant-swatch-2 .swatch-element label').removeClass('sd');
						$('#variant-swatch-2 .swatch-element').removeClass('soldout');
						$('#variant-swatch-2 .swatch-element').find('input').prop('disabled', false);
						$('#variant-swatch-2 .swatch-element').each(function(i,v){
							var _val = $(this).data('value');
							$('.single-option-selector').eq(2).val(_val).change();
							if(check_variant == true){
								if(_avi_op1 == ''){
									_avi_op1 = _key;
								}
								if(_avi_op2 == ''){
									_avi_op2 = _val;
								}
								//console.log(_avi_op1 + ' -- ' + _avi_op2)
							}else{
								_unavi += 1;
							}
						})
						if(_unavi == _count_op3){
							$('#variant-swatch-1 .swatch-element[data-value = "'+_key+'"]').addClass('soldout');
							setTimeout(function(){
								$('#variant-swatch-1 .swatch-element[data-value = "'+_key+'"] input').attr('disabled','disabled');
							})
						}
					})
					$('#variant-swatch-1 .swatch-element[data-value="'+_avi_op1+'"] input').click();
				}
				else if(name.indexOf('2') != -1){
					$('#variant-swatch-2 .swatch-element label').removeClass('sd');
					$('#variant-swatch-2 .swatch-element').removeClass('soldout');
					$('.selector-wrapper .single-option-selector').eq(2).find('option').each(function(){
						var _tam = $(this).val();
						$(this).parent().val(_tam).trigger('change');
						if(check_variant){
							if(_available == '' ){
								_available = _tam;
							}
						}else{
							$('#variant-swatch-2 .swatch-element[data-value="'+_tam+'"]').addClass('soldout');
							$('#variant-swatch-2 .swatch-element[data-value="'+_tam+'"]').find('input').prop('disabled', false);				
						}
					})
					$('.selector-wrapper .single-option-selector').eq(2).val(_available).trigger('change');
					$('#variant-swatch-2 .swatch-element[data-value="'+_available+'"] label').addClass('sd');
				}
			}
			else if (swatch_size == 1) {
				if(name.indexOf('1') != -1){

					$('#variant-swatch-0 .swatch-element').find('input').prop('disabled', false);

					$('#variant-swatch-0 .swatch-element label').removeClass('sd');

					$('#variant-swatch-0 .swatch-element').removeClass('soldout');

					$('.selector-wrapper .single-option-selector').eq(0).find('option').each(function(){

						var _tam = $(this).val();

						$(this).parent().val(_tam).trigger('change');

						if(check_variant){
							_available = _tam;
						} else{
							$('#variant-swatch-0 .swatch-element[data-value="'+_tam+'"]').addClass('soldout');
							$('#variant-swatch-0 .swatch-element[data-value="'+_tam+'"]').find('input').prop('disabled', true);
						}

					})
					$('.selector-wrapper .single-option-selector').eq(0).val(value).trigger('change');
					$('#variant-swatch-0 .swatch-element[data-value="'+ value +'"] label').addClass('sd');

				}
			}
		})
	},
	other: () =>{},
	footerscript: () =>{
		var date = new Date();
		var minutes = 60;
		date.setTime(date.getTime() + (minutes * 60 * 1000));
		if (getCookie('popupNewLetterStatus') != 'closed') {
			$('#popup-btn').trigger('click');
			setCookie('popupNewLetterStatus', 'closed', date);
		};
		var offset = 220;
		var duration = 500;
		jQuery(window).scroll(function() {
			if (jQuery(this).scrollTop() > offset) {
				jQuery('#back-to-top').fadeIn(duration);
			} else {
				jQuery('#back-to-top').fadeOut(duration);
			}
		});
		jQuery('#back-to-top').click(function(event) {
			event.preventDefault();
			jQuery('html, body').animate({
				scrollTop: 0
			}, duration);
			return false;
		});
		window.onscroll = changePos;
		function changePos() {
			var header = $("#header");
			var headerheight = $("#header").height();
			if (window.pageYOffset > headerheight) {		
				header.addClass('scrolldown');
			} else {
				header.removeClass('scrolldown');
			}
		}
	},
	slider_orther: () =>{
		$('#owl-home-flash-sale').owlCarousel({
			smartSpeed: 1000,
			nav: true,
			dots: false,
			loop: false,
			responsiveRefreshRate : 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsive:{
				0:{
					items:2
				},
				480:{
					items:3
				},
				768:{
					items:4
				},
				1000:{
					items:5
				}
			}
		})
		$('#owl-home-promotions').owlCarousel({
			smartSpeed: 1000,
			nav: false,
			dots: true,
			loop: false,
			autoplay: true,
			autoplayHoverPause: true,
			responsiveRefreshRate : 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsive:{
				0:{
					items:1
				},
				480:{
					items:1
				},
				768:{
					items:2
				},
				1000:{
					items:2
				}
			}
		})
		$('#owl-collection-banners').owlCarousel({
			smartSpeed: 1000,
			nav: false,
			dots: true,
			loop: false,
			autoplay: true,
			autoplayHoverPause: true,
			responsiveRefreshRate : 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsive:{
				0:{
					items:1
				},
				480:{
					items:1
				},
				768:{
					items:1
				},
				1000:{
					items:1
				}
			}
		})
		$("#owl-related-products-slider").owlCarousel({
			smartSpeed: 1000,
			nav: true,
			dots: false,
			loop: false,
			autoplay: false,
			autoplayHoverPause: true,
			responsiveRefreshRate : 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsive:{
				0:{
					items:2
				},
				480:{
					items:3
				},
				768:{
					items:4
				},
				1000:{
					items:5
				}
			}
		});
		$(".home-partners-slider").owlCarousel({
			smartSpeed: 1000,
			nav: false,
			dots: true,
			loop: false,
			autoplay: false,
			autoplayHoverPause: true,
			responsiveRefreshRate : 200,
			navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
			responsive:{
				0:{
					items:2
				},
				480:{
					items:3
				},
				768:{
					items:4
				},
				1000:{
					items:6
				}
			}
		});
		$("#owl-customize-variants-products-slider").owlCarousel({
			items: 5,
			itemsDesktop: [1000, 5],
			itemsDesktopSmall: [900, 5],
			itemsTablet: [768, 4],
			itemsMobile: [480, 3],
			navigation: true,
			pagination: false,
			slideSpeed: 1000,
			autoPlay: 3000,
			paginationSpeed: 1000,
			navigationText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>']
		});
	},
	seenproduct: () =>{},
	loadvideo: () =>{
		$("iframe[data-src]").each(function(){
			let src_ = $(this).attr('data-src');
			$(this).attr('src',src_)
		});
	},
	seenproduct: () =>{
		var lastViewProducts = new LastViewProducts({	max: window.shop.maxseen });
		(function saveAlgorithm() {
			lastViewProducts.add(window.shop.handle_product);
		}());
		var product_handle = window.shop.handle_product;
		var last_view_products_current = localStorage.getItem('last_view_products');
		var max_last_view_products = 20;
		if( ! last_view_products_current ) {
			last_view_products_current = [];
		} else {
			last_view_products_current = JSON.parse(last_view_products_current);
		}

		if( last_view_products_current.indexOf(product_handle) == -1 ) {
			if( last_view_products_current.length >= max_last_view_products ) {
				last_view_products_current.shift();
			}

			last_view_products_current.push( product_handle );
			localStorage.setItem('last_view_products', JSON.stringify(last_view_products_current));
		}else{
			var remove_at = last_view_products_current.indexOf(product_handle); 
			last_view_products_current.splice(remove_at, 1);
			last_view_products_current.push(product_handle);
			if( last_view_products_current.length >= max_last_view_products ) {
				last_view_products_current.shift();
			}
		}
		var last_view_products = JSON.parse(localStorage.getItem('last_view_products'));
		if( ! last_view_products ) {
			$(document).ready(function() {
				$('.product-viewed').hide();
			});		
			last_view_products = [];
			return;
		}
		var	display = window.shop.maxseen;
		var display_items = last_view_products.length < display ? last_view_products.length : display;
		var item_idx = 1;   
		while( item_idx <= display_items ) {
			var handle = last_view_products[last_view_products.length -  item_idx];
			Haravan.getProduct( handle, function( product ) {
				var item_product = $('#clone-item .item').clone().removeClass('hide').appendTo('#owl-spdx');
				var tag_saleoff = (product.compare_at_price - product.price) / product.compare_at_price * 100;
				item_product.find('.product-item .product-title > a').html(product.title);
				item_product.find('.product-item .product-img > a > img').attr('src',Haravan.resizeImage(product.featured_image, 'grande'));
				item_product.find('.product-item .product-title > a').attr('href', product.url);
				item_product.find('.product-item .current-price').html(Haravan.formatMoney(product.price,window.shop.formatMoney ));
				if(product.compare_at_price > product.price){
					item_product.find('.product-item .original-price > s').html(Haravan.formatMoney(product.compare_at_price,window.shop.formatMoney ));
					item_product.find('.product-item .product-img .tag-saleoff > span').html(Math.round(tag_saleoff));
				}else{
					item_product.find('.product-item .product-img .tag-saleoff,.product-item .original-price > s').hide();
				}
			});
			item_idx++; 
		}
		setTimeout(function() {
			$("#owl-spdx").owlCarousel({
				smartSpeed: 200,
				nav: true,
				dots: false,
				loop: false,
				autoplay: false,
				rewind: true,
				autoplayHoverPause: true,
				responsiveRefreshRate : 200,
				navText: ['<i class="fa fa-angle-left" aria-hidden="true"></i>', '<i class="fa fa-angle-right" aria-hidden="true"></i>'],
				responsive:{
					0:{
						items:2
					},
					480:{
						items:4
					},
					768:{
						items:4,
					},
					1000:{
						items:5,
					}
				}	
			});
		}, 2000);
	}
}
$(window).load(() =>{
	window.pianomienbac.init();
})
$(document).ready(() =>{
	$(".add-height-img p img").attr('width','600').attr('height','600').addClass('dt-width-auto');
});

/* sort a->z filter vendor collection */
$(function() {
	$.fn.sortList = function() {
		var mylist = $(this);
		var listitems = $('li', mylist).get();
		listitems.sort(function(a, b) {
			var compA = $(a).text().toUpperCase();
			var compB = $(b).text().toUpperCase();
			return (compA < compB) ? -1 : 1;
		});
		$.each(listitems, function(i, itm) {
			mylist.append(itm);
		});
	}
	$("ul#filter-type-sort").sortList();
});
